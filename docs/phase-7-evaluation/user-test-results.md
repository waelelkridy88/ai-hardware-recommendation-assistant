# Phase 7, step B: user test results

Findings from real people using the store chat, read from the chat logs (ADR-0006) with
`scripts/review_chat_logs.py` and from the observation sheet. Chat logs stay on the local
machine; this file only summarizes them.

## Pilot session P0 (2026-12-22)

A parent, not a technical user, looking for a laptop for a primary-school child. Egyptian
Arabic, 6 turns, no help from the observer.

### What worked

- Egyptian Arabic was understood: the school year became `study`, "medium size" became a
  laptop, "around a thousand" became 1,000 AED.
- The two missing items (budget, device) were asked once, together.
- At 1,000 AED the assistant said honestly that nothing fits; no product was invented.
- Every turn took 18-37 seconds (target: 60 seconds on this CPU).

### Findings

| # | Finding | Severity | Decision |
|---|---|---|---|
| 1 | After "nothing fits", "then suggest the ones above a thousand" (اقترح لى اللي فوق الالف) and "suggest what you have" (اقترح لى المتاح عندك) were refused as out of scope, twice. The customer only got products by typing a new budget herself. | Serious | Fixed (below). |
| 2 | "Which one would you pick?" (ترجحلى اي واحد فيهم) after three products was refused as out of scope. | Serious | Fixed (below). |
| 3 | "Medium size" and "easy to use" were silently ignored; the explanation then praised a "small screen". | Medium | Open: screen size could be checked (`screen_inches`); a separate change. |
| 4 | The catalog has no laptop under 1,599 AED; a parent with 1,000 AED is a real customer. | Business | Report to the store; revisits brief decision #8 (no catalog change). |

### Fixes made on 2026-12-22

- **"Nothing fits" now says where suitable products start** ("suitable laptops start at
  1,599 AED. Tell me if you'd like to see them."). `ranking.recommend` returns
  `lowest_suitable_price`.
- **Asking for more after "nothing fits"** (above, higher, what do you have, اللي فوق، المتاح،
  المتوفر, ...) shows the three cheapest suitable products above the budget, one per model,
  each labeled with how much it is over (status `above_budget`). Code recognizes the request;
  the model's out-of-scope label is overridden only in this situation.
- **"Which one?"** (which one, أي واحد، ترجح، انهي, ...) after a recommendation is answered from
  the ranking: the best match, its fit, and the explanation the customer already saw. New action
  `answer`; no model call (0 seconds instead of about 19).

Replaying the session against the live server: the dead-end turns now show three laptops from
1,599 AED, and "which one?" names the best match.

## Related question from the project owner (2026-12-22)

"If a customer writes *I want a laptop for my work*, how is the work field detected?" It was
not: every "work" was read as office work, without telling the customer. A developer or an
architect got office laptops.

Decision: options B and C.

- **C, job titles in the extraction prompt** (`v6-jobs`, now the default): accountant, teacher,
  محاسب -> office; developer, مبرمج -> programming; designer -> graphic_design; video editor ->
  video_editing; architect, civil engineer, مهندس معماري -> cad. A plain "engineer" stays office.
- **B, say the assumption**: when the message has a work word and no job or work software named,
  the assistant recommends office laptops and adds once: "I assumed office work (email, Excel,
  video calls). If your work involves programming, design, video editing or engineering
  software, tell me and I'll update the suggestions." Code decides when, not the model.
- Not chosen: always asking the work field (option A) costs a turn of about 16 seconds. Revisit
  if user tests show customers ignore the note.

Conversation eval with `v6-jobs` (new conversations #14-18): 17/18 on the first run. #15
("I'm a software developer ... for my work") extracted `[office, programming]`; the products
are the same developer laptops, because specs combine by the highest value, so both sets are
accepted (decision 2026-12-22). With that, 18/18. Language 45/45, product integrity 30/30
turns, extraction 16.4 seconds on average (16.3 with `v5-compact`).
