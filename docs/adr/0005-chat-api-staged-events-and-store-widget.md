# ADR-0005: Chat API with staged events, and a store-page chat widget

- **Status:** Accepted
- **Date:** 2026-12-19

## Context

Phase 5 produced a working conversation pipeline (ADR-0004), usable only from a terminal script.
The brief's scenario is an assistant **inside an existing store**, so Phase 6 adds the
integration layer: an HTTP API and a chat widget on a mock store page. The pipeline itself does
not change.

The main question is what the customer sees while waiting. On the development machine
(CPU-only, ADR-0001) a recommendation took about 30 seconds, and the brief asks for the first
words within 10 seconds (section 4, criterion 7).

## Decision

### 1. FastAPI + uvicorn, bound to 127.0.0.1 (`src/hw_assistant/api.py`)

FastAPI (MIT) uses the project's existing Pydantic models, can stream a response, and
documents itself at `/docs`. uvicorn (BSD-3) runs it. Endpoints: `POST /api/chat/new`,
`POST /api/chat` (server-sent events), `GET /api/products`, `GET /api/health`, and the page.

### 2. Staged events, not word-by-word streaming (`src/hw_assistant/service.py`)

One HTTP response carries these server-sent events, in order:

| Event | When | Content |
|---|---|---|
| `status` | at once | a progress sign; the widget shows a typing indicator with a seconds counter |
| `reply` | after extraction | the question, the out-of-scope reply, or the stated assumptions |
| `products` | right after | "I looked for: ..." summary, notes, product cards from the database; the top product's "why" is pending |
| `explanation` | after the model | the top product's "why", **sent whole after the validator** |
| `done` | last | timings |

Streaming the explanation word by word would show the customer text **before** the validator
checks it; an invented number would be read, then replaced. That breaks the project's main
rule (the database and code decide what is true), so the explanation is never streamed.
The 0-second progress sign is not counted as "first words".

Code also writes the customer notes Phase 5 never showed: the converted budget ("Your budget of
2,000 USD is about 7,345 AED"), no match, over budget only, brand not available, and needs the
catalog cannot check (battery life). The search summary shows how the request was read, so a
customer whose "AI work" was read as programming can correct it.

### 3. Plain HTML, CSS and JavaScript for the page (`src/hw_assistant/web/`)

No framework and no build step. Each assistant bubble gets its direction from the language code
decides (`dir="rtl"` for Arabic); product names and specs stay left to right. All server text is
inserted with `textContent` (a test fails on `.innerHTML`), and a Content-Security-Policy allows
only the server's own files. Product images are a neutral placeholder until real photos exist.

### 4. Conversations in memory

A dictionary of session id to `Conversation`, one message at a time per session (a lock),
idle sessions removed after an hour, at most 200. The session id lives only in the page: after a
reload the chat starts fresh, instead of continuing a conversation the customer can no longer see
(changed from `sessionStorage` while building). Conversations are lost when the server restarts.

### 5. Fixes found by live tests

- **Cold start:** Ollama unloads the model after 5 idle minutes; loading it took 66-76 s, so the
  first customer after a quiet period waited over a minute. The server now loads the model when
  it starts and asks Ollama to keep it for 30 minutes (`KEEP_ALIVE`, about 3.2 GB RAM). Measured:
  the model loaded in 8.8 s at server start, before any customer.
- **Timeout:** extraction had none; a hung model call would lock a conversation for ever. Now 120 s.
- **"thanks"** was labeled out of scope and sent to customer service; thanks-only messages are now
  handled by code, without a model call ("You're welcome! Would you like to change anything...").

### 6. Extraction prompt `v5-compact`

`experiments/latency_breakdown.py` measured where the time goes (one run, warm model):

| Step | Prompt tokens / time | Output tokens / time |
|---|---|---|
| Extraction | 682 / 1.4-2.0 s | 98 / 24-27 s |
| Explanation | 271 / 0.3 s (cached) | 25 / 5.4 s |

The hypothesis that the two prompts evict each other from Ollama's cache was **rejected**: prompt
processing stays at 0.3-2 s. The cost is the output: the model wrote indented JSON over 14 lines.
`v5-compact` is `v4-hybrid` plus one line asking for compact JSON on one line:

| Set | Measure | v4-hybrid | v5-compact |
|---|---|---|---|
| Main (32) | Fully correct | 29 | 28 |
| Hold-out (12) | Fully correct | 11 | 11 |
| Main (32) | Average output tokens | 90 | 66 |
| Main (32) | Average time | 23.8 s | 17.1 s |

Changes per scenario: v5 now accepts two customers v4 refused as "not sold" (#21 architecture
student, hold-out #103 podcasts: lost sales). It labels the gold-price question (#19) "not sold"
instead of "off topic" (already listed as unstable in ADR-0002), adds `general` to an
out-of-scope message (#25, no effect on the reply), and picks `office` for a travel laptop
(hold-out #111, an allowed value that conflicts with that scenario's `missing_info`
expectation). Judged by the effect on customers, v5 is better, and it became the default.

## Results

Conversation eval (`eval/run_conversation_eval.py --prompt v5-compact`, 13 conversations,
39 messages, real model end to end, one run):

| Measure | Phase 5 (v4-hybrid) | Phase 6 (v5-compact) | Brief target |
|---|---|---|---|
| Conversations fully correct | 13/13 | **13/13** | >= 90% |
| Language consistency | 39/39 | **39/39** | 100% |
| Product integrity | 24/24 turns, 67 products | **24/24 turns, 67 products** | 100% |
| Top explanation from the model | 23/23 | **23/23** | — |
| Extraction time | 19.2 s average | **16.3 s** average, 25.3 s max | — |
| First real words (reply or cards) | — | **16.3 s** average, 25.3 s max; **0/39 within 10 s** | 10 s |
| Complete recommendation | — | **27.8 s** average, 46.8 s max | — |
| Top explanations naming a product fact | — | **1/23** | — |

## Consequences

- **The 10-second target is not met on this machine**, and cannot be with a 4B model generating
  about 4 tokens per second: extraction alone needs about 66 tokens. The brief now records a target
  for CPU-only hardware (decision #11); the 10-second target stays a hypothesis for a machine
  with a GPU, not yet measured.
- **Explanations are correct but generic.** Only 1 of 23 model texts names a fact of the product
  ("strong processor, great graphics..." fits any gaming laptop). The prompt asks for "plain words
  a non-technical customer understands", and the validator rewards text without numbers. The cards
  already show the specs. A prompt that names the one component that matters most for the use,
  then says what it means in plain words, is a Phase 7 candidate, measured with the same metric.
- A live browser test took 61 s + 39 s for one Arabic message, twice the eval times. It did not
  happen in the eval; the likely cause is CPU contention (browser screenshots or a second
  server), but this is not confirmed.
- Conversations live in one server process: no restart survival, no second server. Enough for
  a local demo; a database table would be needed for real use.

## Alternatives considered

- **Gradio or Streamlit:** a chat demo in a few lines, but not a widget inside a store page.
- **WebSocket:** two-way, which the chat does not need; more complex than one streamed response.
- **Word-by-word streaming of the explanation:** faster-looking, but shows unchecked text.
- **Shorter JSON keys** (for example `u` for `use_cases`): fewer tokens still, but meaningful
  key names help the model; not tried, because compact JSON was enough for one experiment.
- **A smaller model:** faster, but rejected for accuracy in Phase 1 (ADR-0001).
- **Keeping the model loaded for ever (`keep_alive: -1`):** no cold start at all, but 3.2 GB of
  the machine's 8 GB RAM held even when nobody uses the store.
