"""Watch the chat API's staged events arrive, with the time of each (Phase 6, step A).

Start the server first, in its own terminal:

    uv run uvicorn hw_assistant.api:app --host 127.0.0.1 --port 8000

Then, in a second terminal:

    uv run scripts/try_api.py                        # a short scripted English chat
    uv run scripts/try_api.py --arabic               # the same chat in Arabic
    uv run scripts/try_api.py --interactive          # type your own messages

Each line shows the seconds since the message was sent. The time of the first "reply" is what
the customer waits for the first real words; "status" arrives at once and is only a progress sign.
"""

import argparse
import json
import sys
import time

import httpx

SCRIPTS = {
    "en": ["Hi, I need a laptop for programming", "around 5000 dirhams", "thanks"],
    "ar": ["السلام عليكم، أبغى لابتوب للبرمجة", "حوالي 5000 درهم", "تمام"],
}


def show(event: dict, seconds: float) -> None:
    kind = event["type"]
    prefix = f"  {seconds:5.1f} s  {kind:<11}"
    if kind == "status":
        print(f"{prefix} (typing indicator)")
    elif kind == "reply":
        print(f"{prefix} action={event['action']} language={event['language']}"
              + (f" asked={','.join(event['asked'])}" if event["asked"] else "")
              + (" (conversation cleared)" if event["restarted"] else ""))
        for line in event["text"].splitlines():
            print(f"{'':22}{line}")
    elif kind == "products":
        print(f"{prefix} status={event['status']}")
        print(f"{'':22}{event['summary']}")
        for note in event["notes"]:
            print(f"{'':22}note: {note}")
        for n, item in enumerate(event["items"], 1):
            over = f" - {item['over_budget_by_aed']} AED over budget" if item["over_budget_by_aed"] else ""
            print(f"{'':22}{n}. {item['name']} - {item['price_aed']} AED - fit {item['fit_score']}/4{over}")
            print(f"{'':25}why: {item['why'] if item['why'] else '(being written...)'}")
    elif kind == "explanation":
        print(f"{prefix} {event['code']} [{event['source']}]")
        print(f"{'':22}{event['why']}")
    elif kind == "done":
        print(f"{prefix} server timings: {event['timings']}")
    else:
        print(f"{prefix} {event}")


def send(client: httpx.Client, session_id: str, message: str) -> None:
    print(f"\nCUSTOMER: {message}")
    start = time.perf_counter()
    with client.stream("POST", "/api/chat", json={"session_id": session_id, "message": message}) as response:
        if response.status_code != 200:
            response.read()
            print(f"  HTTP {response.status_code}: {response.json().get('detail')}")
            return
        for line in response.iter_lines():
            if line.startswith("data: "):
                show(json.loads(line[6:]), time.perf_counter() - start)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--arabic", action="store_true")
    parser.add_argument("--interactive", action="store_true")
    args = parser.parse_args()

    with httpx.Client(base_url=args.url, timeout=httpx.Timeout(10, read=180)) as client:
        try:
            session_id = client.post("/api/chat/new").json()["session_id"]
        except httpx.ConnectError:
            sys.exit(f"No server at {args.url}. Start it first (see the top of this file).")
        if args.interactive:
            print("Type a message (empty line to quit). Type /new to start a new chat.")
            while message := input("\n> ").strip():
                if message == "/new":
                    session_id = client.post("/api/chat/new").json()["session_id"]
                    print("  (new chat)")
                    continue
                send(client, session_id, message)
            return
        for message in SCRIPTS["ar" if args.arabic else "en"]:
            send(client, session_id, message)


if __name__ == "__main__":
    main()
