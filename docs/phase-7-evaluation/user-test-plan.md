# User test plan (Phase 7, step B)

## Why

Every evaluation so far used messages written by the people who built the assistant, or by
the project owner attacking it. Real customers word things in ways we did not think of. This
step watches a few real people use the store page, to find:

- where they get stuck or confused,
- what they ask that the assistant does not handle,
- whether they trust the recommendations enough to buy,
- data for two open questions in the problem brief: Arabizi replies (open question 1) and
  "AI work" (open question 3).

This is a small qualitative test (3 to 5 people), not a statistical one. Five users find most
of the usability problems in a product; the goal is to find problems, not to measure a rate.

## Participants

3 to 5 people, as different as possible:

| # | Profile | Why |
|---|---|---|
| P1 | Non-technical, Arabic speaker (Gulf dialect if possible) | The brief's main persona: does not know hardware terms |
| P2 | Non-technical, English speaker | The same, in English |
| P3 | Student or parent buying for a student | The low-budget persona (budget near the cheapest products) |
| P4 | Gamer or developer | Knows the terms; will notice wrong specifications |
| P5 (optional) | Someone who writes Arabizi or mixes Arabic and English in chat | Data for open question 1 |

Not the project owner, and not anyone who has read the code or the prompts.

## Setup

- **On the development laptop, in person.** The server listens only on 127.0.0.1, so it cannot
  be reached from another device. Do not change it to 0.0.0.0 for the test: that would expose
  an unauthenticated service to the network.
- Restart the server before the first session, so it runs the current code with chat logging:
  `uv run uvicorn hw_assistant.api:app --host 127.0.0.1 --port 8000`. The start-up log must show
  `chat log: logs\chats (kept 30 days)`.
- Close other heavy programs: the model needs the CPU, and answers take about 30 seconds.
- Open http://127.0.0.1:8000/ and start a **New chat** for each participant.
- Write down each participant's start time, so their chats can be found in the log.

## Consent (read to each participant)

> This is a learning project, not a real shop: nothing will be bought. I'm testing the
> assistant, not you, so there are no wrong answers. Your chat is saved on this laptop only, to
> improve the assistant, and deleted after 30 days; emails and phone numbers are hidden
> automatically. Please don't type personal details such as your name or address. You can stop
> at any time. Is that OK?

Only continue with a clear yes.

## During the session (about 20 minutes)

- Give one task card at a time. Ask the participant to **think aloud**: say what they expect and
  what surprises them.
- **Do not help**, explain the assistant, or suggest words. If they are stuck for two minutes,
  move to the next card and write down where they were stuck.
- Write observations on the sheet below: quotes, confusion, waiting, what they ignore.

## Task cards

Written as goals, in everyday words, without the assistant's terms (no "use case", "form
factor" or "RAM"). Give each card in the participant's language. Participants may add or change
details to fit their real life.

1. **Your own next computer.** Think of the next computer you would really buy. Use the
   assistant to find one you would be happy with.
   *(Arabic: فكّر في الجهاز القادم الذي ستشتريه فعلاً. استخدم المساعد لتجد جهازاً يرضيك.)*
2. **A gift for a student.** Your niece starts university next month. She needs something for
   her studies and online classes. You can spend about 2,000 dirhams.
   *(Arabic: ابنة أختك تبدأ الجامعة الشهر القادم وتحتاج جهازاً للدراسة والمحاضرات عن بعد. ميزانيتك
   حوالي 2,000 درهم.)*
3. **Change your mind.** After you see the suggestions in task 1 or 2, change one thing (a
   lower budget, or a laptop instead of a desktop) and see what happens.
   *(Arabic: بعد رؤية الاقتراحات، غيّر شيئاً واحداً، مثل ميزانية أقل أو لابتوب بدل كمبيوتر مكتبي.)*
4. **Working with AI.** A friend says you need a strong computer "to work with AI". Ask the
   assistant what you should buy. (Data for open question 3.)
   *(Arabic: صديقك يقول إنك تحتاج جهازاً قوياً "للشغل على الذكاء الاصطناعي". اسأل المساعد ماذا تشتري.)*
5. **Free question.** Ask the assistant anything you would want to know before buying.
   *(Arabic: اسأل المساعد أي سؤال تحب أن تعرفه قبل الشراء.)*

## Observation sheet (one per participant)

| | |
|---|---|
| Participant, profile, language | |
| Start time (to find the chat log) | |
| Task 1: done? stuck where? quotes | |
| Task 2: done? stuck where? quotes | |
| Task 3: done? stuck where? quotes | |
| Task 4: what did the assistant search? was the participant satisfied? | |
| Task 5: what did they ask? | |
| Waiting: did they give up, switch tabs, comment on the time? | |
| Anything they ignored or misread (notes, labels, "over budget", the explanation) | |

## After the session: three questions

1. Would you trust these suggestions enough to buy one? Why or why not? (1 = not at all, 5 = fully)
2. What was confusing or annoying?
3. What did you expect the assistant to do that it did not do?

## After all sessions

1. Run `uv run scripts/review_chat_logs.py --since <date of the first session>`. It lists every
   session and marks turns worth a closer look (out of scope, rejected explanation, no match,
   errors, slow turns, "AI" requests, Arabizi).
2. Read the marked turns next to the observation sheets. For each problem, write a finding: what
   happened, how often, how bad for the customer.
3. Turn representative cases into candidate entries for `eval/conversations.yaml`, reviewed by a
   person. Rule from ADR-0006: logged conversations are never used to tune a prompt that is
   then scored on the hold-out set.
4. Decide, with the data, open questions 1 (Arabizi) and 3 ("AI work"), or record why the data
   was not enough.
5. Record the results in `docs/phase-7-evaluation/user-test-results.md`.
