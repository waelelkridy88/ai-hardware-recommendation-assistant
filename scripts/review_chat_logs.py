"""Review the chat logs (ADR-0006) after user tests (Phase 7, step B).

    uv run scripts/review_chat_logs.py                       # all logs in logs/chats
    uv run scripts/review_chat_logs.py --since 2026-12-22    # from this UTC date on
    uv run scripts/review_chat_logs.py --dir path/to/logs

Groups the turns by session and marks the ones worth a closer look, with the reason. It does
not judge whether an answer was good: a person does that, next to the observation sheets. The
review sheet is written to eval/results/ (not committed), because it contains customer text.

Marks:
    error        the turn failed or did not finish (customer left, or an error)
    out_of_scope the assistant declined the message
    no_match     no product fitted, or only an over-budget one, or the brand was not available
    template     the model's explanation was rejected or failed, and a template was shown
    notice       a safety notice was shown (code removed, prices fixed, keep polite, ...)
    slow         the turn took longer than the CPU target for a complete answer (60 s)
    asked_again  the assistant was still asking questions at turn 3 or later
    restarted    the customer started over
    ai_work      the customer mentioned AI (problem brief, open question 3)
    arabizi      Arabic written in Latin letters (problem brief, open question 1)
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

from hw_assistant.chatlog import DEFAULT_DIRECTORY
from hw_assistant.conversation import NOTICES
from hw_assistant.rules import detect_reply_language

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "eval" / "results"
SLOW_SECONDS = 60      # problem brief, decision #11: complete answer within 60 s on CPU
_AI = re.compile(r"\bA\.?I\b|artificial intelligence|machine learning|deep learning|\bLLMs?\b|\bML\b"
                 r"|ذكاء (ال)?اصطناعي|تعلم (ال)?آل[ةي]", re.IGNORECASE)
_ARABIC_LETTER = re.compile(r"[\u0600-\u06FF]")
_NOTICE_TEXTS = {text: name for name, by_language in NOTICES.items() for text in by_language.values()}
_FILE_DATE = re.compile(r"chats-(\d{4}-\d{2}-\d{2})\.jsonl$")


def read_records(directory: Path, since: date | None = None) -> list[dict]:
    records = []
    for path in sorted(directory.glob("chats-*.jsonl")):
        match = _FILE_DATE.search(path.name)
        if not match or (since and date.fromisoformat(match.group(1)) < since):
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                records.append(json.loads(line))
    return records


def marks(record: dict) -> list[str]:
    """Why a turn is worth a closer look; empty if nothing stands out."""
    out = []
    if record.get("error") or not record.get("completed", True):
        out.append("error")
    if record.get("action") == "out_of_scope":
        out.append("out_of_scope")
    result = record.get("result") or {}
    if result.get("status") in ("no_match", "over_budget_only", "brand_not_available"):
        out.append("no_match")
    if record.get("explanation_error") or any(
            e.get("rejected_because") or e.get("source") == "template" for e in record.get("explanations") or []):
        out.append("template")
    reply = record.get("reply") or ""
    if any(line in _NOTICE_TEXTS for line in reply.splitlines()):
        out.append("notice")
    if sum((record.get("timings") or {}).values()) > SLOW_SECONDS:
        out.append("slow")
    if record.get("action") == "ask" and record.get("turn", 0) >= 3:
        out.append("asked_again")
    if record.get("restarted"):
        out.append("restarted")
    message = record.get("message") or ""
    if _AI.search(message):
        out.append("ai_work")
    if not _ARABIC_LETTER.search(message) and detect_reply_language(message) == "ar":
        out.append("arabizi")
    return out


def notices_in(record: dict) -> list[str]:
    return [_NOTICE_TEXTS[line] for line in (record.get("reply") or "").splitlines() if line in _NOTICE_TEXTS]


def review(records: list[dict]) -> str:
    sessions: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        sessions[r["session"]].append(r)
    counts: Counter = Counter()
    for r in records:
        counts.update(marks(r))
    seconds = [sum((r.get("timings") or {}).values()) for r in records if r.get("timings")]
    recommended = sum(any(t.get("action") == "recommend" for t in turns) for turns in sessions.values())

    lines = ["# Chat log review", "",
             f"{len(sessions)} sessions, {len(records)} turns; {recommended} sessions reached a recommendation.",
             f"Turn time: average {sum(seconds) / len(seconds):.1f} s, longest {max(seconds):.1f} s." if seconds else "",
             "", "| Mark | Turns |", "|---|---|"]
    lines += [f"| {name} | {n} |" for name, n in counts.most_common()] or ["| (none) | 0 |"]
    lines += ["", "Read each marked turn next to the observation sheet. Write findings in "
              "docs/phase-7-evaluation/user-test-results.md.", ""]

    for sid, turns in sorted(sessions.items(), key=lambda item: item[1][0]["time"]):
        turns.sort(key=lambda r: r.get("turn", 0))
        lines += [f"## Session {sid[:8]}, started {turns[0]['time']}, {len(turns)} turns", ""]
        for r in turns:
            m = marks(r)
            flag = f" **[{', '.join(m)}]**" if m else ""
            lines.append(f"**Turn {r.get('turn')}** ({r.get('language')}, `{r.get('action')}`, "
                         f"{sum((r.get('timings') or {}).values()):.0f} s){flag}")
            lines.append(f"- Customer: {r.get('message')}")
            if r.get("reply"):
                lines.append("- Assistant: " + r["reply"].replace("\n", " / "))
            result = r.get("result")
            if result:
                lines.append(f"- Searched: {result.get('summary')} Status `{result.get('status')}`.")
                lines += [f"- Note: {note}" for note in result.get("notes") or []]
                lines.append("- Products: " + ("; ".join(
                    f"{p['code']} ({p['price_aed']} AED, fit {p['fit_score']})" for p in result.get("products") or [])
                    or "none"))
            for e in r.get("explanations") or []:
                why = e.get("why") or ""
                lines.append(f"- Why ({e.get('source')}): {why}"
                             + (f" — rejected: {e['rejected_because']}" if e.get("rejected_because") else ""))
            if r.get("understood"):
                u = r["understood"]
                lines.append(f"- Understood: scope `{u.get('scope')}`, uses {u.get('use_cases')}, "
                             f"budget {u.get('budget_amount')} {u.get('budget_currency') or ''}, "
                             f"device `{u.get('form_factor')}`, brands {u.get('brand_preferences')}")
            if r.get("error"):
                lines.append(f"- Error: {r['error']}")
            lines.append("")
    return "\n".join(lines)


def parse_date(text: str) -> date:
    """YYYY-MM-DD, or DD/MM/YYYY as dates are written in the UAE (day first, never month first)."""
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            pass
    raise argparse.ArgumentTypeError(f"{text!r} is not a date; use 2026-12-22 or 22/12/2026")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", type=Path, default=ROOT / DEFAULT_DIRECTORY)
    parser.add_argument("--since", type=parse_date,
                        help="first UTC date to include: 2026-12-22 or 22/12/2026 (day first)")
    args = parser.parse_args()

    records = read_records(args.dir, args.since)
    if not records:
        print(f"No chat logs in {args.dir}" + (f" since {args.since}" if args.since else "") + ".")
        return
    sheet = review(records)
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"log-review-{datetime.now():%Y%m%d-%H%M%S}.md"
    out.write_text(sheet, encoding="utf-8")
    print("\n".join(sheet.splitlines()[:12]))
    print(f"\nReview sheet: {out}")


if __name__ == "__main__":
    main()
