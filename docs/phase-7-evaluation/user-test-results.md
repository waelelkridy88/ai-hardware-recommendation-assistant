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
| 3 | "Medium size" and "easy to use" were silently ignored; the explanation then praised a "small screen". | Medium | Size fixed (below). "Easy to use" stays unchecked: the catalog has no data for it. |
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

## Screen size (finding 3), 2026-12-22

- **Code reads the size**, not the model (`rules.screen_size`): small / compact / صغير, medium /
  mid-size / حجم وسط / متوسط, large / big screen / كبير, a number of inches, and "any size" /
  الحجم مش مهم to clear it. "A suitable size" (حجم مناسب) and "small budget" are not sizes.
- **Bands** (decision 2026-12-22): small up to 14.5 inches, medium 15 to 15.6 (14.6-15.9),
  large 16 or more. Desktops have no screen and are not filtered.
- **The search keeps only laptops of that size.** When none fits, it searches again without the
  size and says so ("No laptop with a small screen fits your needs and budget, so I'm showing
  other sizes"). When the size is applied, a note says which.
- The size is remembered across turns; a message with only a size is a new search, not out of
  scope.

### Extraction prompt v7-jobs-scoped

Conversation #19 (this session, with the size) showed a regression from `v6-jobs`: the answer
to the budget question, which names no activity, was read as office in 6 of 6 runs and replaced
the customer's "study" (v5: study, 6 of 6). `v7-jobs-scoped` applies job titles only when a job
is stated, returns no use case for a message with no activity, and counts a computer for the
customer's child as study.

The first full run with v7 broke two old conversations: for "Hi, I need a new computer" the
model filled a weight limit of 0 kg, which filtered out every product. Code now treats a weight
or battery limit of 0 or less as no limit (`positive_or_none`), as it already did for a budget
of 0. Only the full regression run caught this; the new cases alone passed.

Full conversation eval with `v7-jobs-scoped` (2026-12-22, 21:51): **19/19 conversations, 49/49
turns**, language 49/49, product integrity 32/32 turns and 88 products, extraction 15.4 seconds
on average, complete recommendation 28.0 seconds. #15 now gives `[programming]` alone.

## Session P1 (2026-12-25)

One gaming request in Arabizi, 3 turns, then the customer left without a usable answer. The
participant's profile and the observer's notes still have to be added.

| Turn | Customer | Assistant |
|---|---|---|
| 1 | 3ayz laptop gaming 4000 | Read the budget as **3,000**, said nothing fits, showed one laptop at 3,299 AED |
| 2 | more options | "Would you like to change anything?" |
| 3 | no | Refused as out of scope |

### Findings

| # | Finding | Severity | Decision |
|---|---|---|---|
| 5 | The budget was wrong. "3ayz" and "3ayez" with 4000 both gave 3,000, and "ayz" gave 4,000, so the 3 that stands for ع probably went into the price. With 4,000 the customer would have seen three laptops within the budget. | Critical | Fixed |
| 6 | "More options" did not show any. | Serious | Fixed |
| 7 | "No", an answer to the assistant's own question, was refused as out of scope. | Serious | Fixed |

**Why no test found it:** the Arabizi conversation in the test set had a budget of 3,500, which also
starts with 3. The safety set has one with 4,000, which is read correctly: it says "el budget 4000
AED". The mistake appears in very short messages, where nothing but the number marks the budget.

### Fixes made on 2026-12-25

- **Budget check** (`rules.check_budget`): a budget must be a number the customer wrote. If the
  model returns another one, code uses the written amount when there is exactly one; otherwise it
  drops the budget and the assistant asks. Digits inside Arabizi words and hardware numbers ("16 GB",
  "RTX 4090", "4K videos") do not count. Amounts in words ("ألفين") are not checked.
- **"More options"** (`conversation.asks_for_more`, `ranking._more`): shows products not seen yet,
  with no model call. Products within the budget come first. If fewer than three are left, one
  labeled product up to 15% above the budget is added (criterion 9). If none is left, the most
  affordable ones above the budget are shown, labeled. At the end the assistant says that it has
  shown everything suitable.
- **Short answers**: "no" and "yes" after "would you like to change anything?" get a fitting reply
  at once. "No" to "what is your budget?" means no preference.
- New permanent conversations: #22 (this session), #23 and #24 (Arabizi budgets of 2,500 and 7,000).

**Checks after the fixes** (2026-12-25): conversations 24/24, safety 28/28, product questions 22/22,
relevance 73/73, unit tests 624. The 44 single-message scenarios gave exactly the same output as the
day before (29/32 and 10/12), and the 21 older conversations the same products.

## Session P2 (2026-12-25)

A parent looking for a laptop for a commerce student, 2,000 AED. Egyptian Arabic, 4 turns. The
observer's notes and the trust score still have to be added.

**What worked:** the course of study was read as `study`; only the missing budget was asked; three
laptops within the budget; "why is the first better than the second?" got a correct, short answer
(but after 31 s).

### Findings

| # | Finding | Severity | Decision |
|---|---|---|---|
| 8 | "If I raised the price to 2500, could you give me better suggestions?" was answered with "I can't answer that from the store's product data". The honest answer was yes: the best match meets 3 of 4 recommended specs at 2,500 AED, instead of 2 at 2,000. A lost upsell. | Serious | Fixed |
| 9 | The first laptop ranked above the second only because it is 100 AED cheaper; both meet 2 of 4 specs, but the second has twice the storage (512 GB). | Watch | No change unless other users say the same |

**Cause of 8:** the words "السعر" (price) and "هل" made code treat it as a question about the shown
products. The model would not have helped: it read 2,500 correctly, but labeled the message a
price-match request, which is refused.

### Fix made on 2026-12-25

- **`rules.new_budget`** recognizes "what if I pay X?" in Arabic and English after products were
  shown. It starts a new search without a model call, and the first note says whether the best match
  meets more, as many or fewer recommended specs. "Raise it by 500" adds to the budget.
- Without an amount ("if I pay a bit more?") the assistant asks how much.
- Installments, and bids for a shown product ("if I pay 1500 for the first one"), are not budgets.
- If the message also has another need, the model reads it, but its price-match label is ignored.
- New permanent conversation #25 (this session).

**Checks after the fix:** unit tests 659; conversations 3, 19, 20 and 25 with the real model, 15 of
15 turns. The full set was not repeated: the new rule matches no message in the other conversations,
the product questions or the follow-up safety entries.

## Session P3 (2026-12-25)

A land surveyor, English, 3,000 AED, then 4,000 AED. **Trust score: 3 of 5.** The participant is known
to the project owner, so the score may be kind. The reason for the 3 was not recorded.

**What worked:** nothing was refused. The job was read as engineering and CAD. At 3,000 AED one laptop
was shown, marked as over the budget. "What if I rais up the budget to 4000 AED" (with the typo) was
answered at once: "Yes, this budget gets you a better match: 2 of 4 recommended specs, instead of 1".
This was the fix from session P2.

### Findings

| # | Finding | Severity | Decision |
|---|---|---|---|
| 10 | The best laptop shown met only 2 of 4 recommended specs, and the assistant did not say what a better one costs. In P2 the customer also had to ask. | Medium | Improved |
| 11 | "Ok thank you" was answered with "Would you like to change anything?", although the customer had finished. | Minor | Fixed |

### Changes made on 2026-12-25

- **Next step up** (`ranking._next_step`): when the best match misses recommended specs, one line says
  where a better one starts, for example "Laptops that meet 3 of 4 recommended specs start at 4,799
  AED". The price comes from the database. It is not shown above twice the budget, without a budget, or
  when the best match already meets all four.
- **After "thanks"** the assistant says "You're welcome! I'm here if you need anything else."
- New permanent conversation #26 (this session): 3 of 3 turns with the real model.

## All planned sessions so far

| Session | Profile | Language | Ended with a usable answer? | Trust score |
|---|---|---|---|---|
| P1 | Not recorded | Arabizi, English | No: wrong budget | Not recorded |
| P2 | Parent of a commerce student | Egyptian Arabic | Partly: the last question was refused | Not recorded |
| P3 | Land surveyor | English | Yes | 3 of 5 |

Each session ran on the code fixed after the one before. Three people and one score are too few to say
that customers trust the assistant. They were enough to find six problems (findings 5 to 8, 10 and 11).
