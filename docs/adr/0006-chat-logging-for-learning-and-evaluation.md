# ADR-0006: Chat logging for learning and evaluation

- **Status:** Accepted
- **Date:** 2026-12-20

## Context

Until now, the only conversations the assistant has been measured on are the ones we wrote
(`eval/conversations.yaml`, the extraction sets). Real customers use phrasings, dialects and
requests we did not think of, and the Phase 6 live tests found problems the evaluation set never
showed (the cold start, "thanks" sent to customer service, "AI work" read as programming).

To learn from real use we need a record of each turn: what the customer wrote, what the model
understood, what the code searched and showed, whether the explanation was accepted, and how long
each stage took. Without it, a bad answer seen in a demo cannot be traced to the stage that
caused it, and speed claims rest only on test runs.

Customer messages are free text, so some will contain personal data (a name, a phone number, an
email). In the UAE this is personal data under the Personal Data Protection Law (Federal
Decree-Law No. 45 of 2021). The store is a mock, but the design should be one that a real store
could keep.

## Decision

### 1. One JSON line per turn, one file per UTC day (`src/hw_assistant/chatlog.py`)

Records are appended to `logs/chats/chats-YYYY-MM-DD.jsonl`. The folder is in `.gitignore` and
the logs never leave the machine.

Options considered:

| Option | For | Against |
|---|---|---|
| **JSONL files** (chosen) | No schema or migration; append-only; easy to read, grep, and turn into evaluation YAML; same pattern as `eval/results/` | No SQL queries; a file per day to combine |
| PostgreSQL table (JSONB) | SQL queries across turns | Puts customer text in the catalog database, which is the product source of truth; needs a migration |
| Logging stack (Loki, Elasticsearch) | Search and dashboards | Several services to run on an 8 GB laptop, for a few hundred records |

The logger is one small class, so a database writer can replace it later if querying the files
becomes painful.

### 2. What a record holds

Session id (random, from ADR-0005), turn number, language, the customer message (masked), the
question the customer was answering, model and prompt versions, the action and reply, the
requirements extracted from this message and the merged requirements, the search status, summary
and notes, the recommended product codes with price and fit score, each explanation with its
source (`llm` or `template`) and why a model text was rejected, the stage timings, whether the
turn completed, and the error type if it failed.

Not recorded: IP address, browser details, request headers, or any other client data. Product
names and specifications are not copied; the product code points to the catalog record.

### 3. Privacy rules in code

- **Masking before writing.** Emails become `[email]`; any run of 9 or more digits, allowing
  spaces, dashes and a leading "+", becomes `[number]` (phones, card numbers, Emirates ID).
  Western, Arabic-Indic and Persian digits are covered. Budgets ("5000", "5,000") and model
  numbers ("RTX 4060") are kept, because they are what the logs are for. Masking is done by
  code, not by the LLM, so it is predictable and tested.
- **Notice in the widget**, in English and Arabic: chats are saved on this computer to improve the
  assistant; please don't type personal details.
- **Retention:** files older than 30 days are deleted when the server starts and once a day while
  it runs.
- **Switch:** `CHAT_LOG_ENABLED=0` turns logging off; `CHAT_LOG_DIR` and
  `CHAT_LOG_RETENTION_DAYS` change the folder and the period. Tests always run with logging off.

Masking is a safety net, not a guarantee: a name or an address in free text is not detected. A
real deployment would also need a privacy notice, a lawful basis and a way to delete one
customer's records on request.

### 4. Logging never affects the customer

The record is written after the last event has been sent, so it adds no waiting time. A failure
to write is reported in the server log and the chat goes on. If the customer leaves mid-turn, the
record is still written, with `completed: false` and the events sent so far.

## Consequences

- Each real conversation can now be replayed stage by stage, and real timings can be compared with
  the evaluation runs.
- The next step is a reviewed path from logs to the evaluation set: a script that picks out
  candidate turns (rejected explanations, out-of-scope replies, errors, slow turns) for a person
  to label. Logged turns must not be used to tune prompts that are then scored on the hold-out
  set, or the hold-out stops measuring anything.
- The logs hold customer text. They stay local, are masked, and are deleted after 30 days.

## How it is tested

`tests/test_chatlog.py`: the fields of a recommendation, question, rejected-explanation and failed
turn; masking (and what it keeps); a customer who leaves mid-turn; a write failure that does not
break the chat; the on/off switch and settings; one file per day and retention; Arabic written as
text; the API wiring; the widget notice. A live run with the real model wrote three correct
records.
