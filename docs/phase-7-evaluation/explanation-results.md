# Phase 7, step C: concrete explanations

## The problem

In the conversation eval of 2026-12-23, 1 of 30 model explanations named a product fact; the
rest were generic praise ("a strong processor, enough memory"). Reading them showed something
worse: some contradict the limitation note that code adds right after them.

> MSI Cyborg 15: "... plus enough memory and storage to handle editing tasks smoothly. Note: its
> 16 GB RAM is below the recommended 32 GB; its 512 GB SSD is below the recommended 1 TB SSD."

Prompt `v2-strengths` receives every spec value and is trusted to praise only the good ones. The
validator looks for invented numbers, and vague praise has none.

## Prompt v3-named-facts

- The model receives only the strengths, as ready phrases chosen by code (`explanation.strengths`).
- It must name two or three of them with exact values and say what each one helps with.
- Code replaces the text with the template when it names no product fact, or talks about a spec
  below the recommended level (`check_grounded`).

## Comparison (2026-12-23, 6 cases in English and Arabic, one run)

`uv run eval/run_explanation_eval.py --versions template v2-strengths v3-named-facts`

| Measure | Template (no model) | v2-strengths | v3-named-facts |
|---|---|---|---|
| Names a product fact | 12/12 | 1/12 | 12/12 |
| Praises a spec below the recommendation | 0/12 | 4/12 | 0/12 |
| Model text accepted | - | 12/12 | 12/12 |
| Average time | 0.0 s | 15.0 s | 18.9 s |

### What the automatic measures do not show (read by hand)

- **v3 promises performance that no data supports**, in all 12 texts: "run modern games smoothly",
  "fast game performance", "without stopping" (دون توقف). The prompt forbids invented speeds, but
  the model fills the "what it helps with" part with them. The catalog has no benchmark data.
- **Arabic v3 reads poorly**: English phrases are pasted into the sentence
  ("light, 1.30 kg يُساعِد على حمله").
- The template is exact and instant, but does not say what a spec is good for.

## Decision: benefit sentences written by code

Project owner, 2026-12-23. What a part helps with is stable knowledge, so it is written once in
`config/benefits.yaml`, reviewed once, and filled with database values by code (`benefits.py`).
See the update in [ADR-0004](../adr/0004-conversation-and-grounded-explanations.md).

> 16 GB RAM helps keep several files and browser tabs open together. The Intel Core i5-1335U
> processor suits Excel, email and video calls. The 15.6 inch screen gives room for wide tables
> and documents.

| Measure (same 12 cases) | Benefits |
|---|---|
| Names a product fact | 12/12 |
| Praises a spec below the recommendation | 0/12 |
| Average time | 0.0 s |

Every product that a budget of 1,500 to 20,000 AED can reach was also checked, for each use, in
both languages: 228 texts, none praises a weak spec. A unit test rejects sentences that promise
performance ("smooth", "fast", "perfect" and their Arabic equivalents).

Drafting errors found by checking against the catalog: Apple graphics are not a "graphics card",
workstation cards are not "made for games", and Revit does not run on macOS.

### Live results with benefits as the default (2026-12-23, one run)

| Measure | Before (`v2-strengths`) | Benefits |
|---|---|---|
| Conversations fully correct | 19/19 | 19/19 |
| Product integrity | 32/32 turns, 88 products | 32/32 turns, 88 products |
| Top explanations naming a product fact | 1/30 | 30/30 |
| Complete recommendation, average | 29.5 s | 16.2 s |
| Safety set, automatic checks | 25/26 (26/26 after #4 was accepted) | 26/26 |

The safety check "prices in model text" can no longer fail, because no model text is shown.

### Known limits

- The project owner approved the wording on 2026-12-23. Test users have not judged it yet.
- For CAD desktops at 6,000 to 6,500 AED the top product is a Mac mini, although Revit and
  SolidWorks have no macOS version. This is a ranking gap, not an explanation gap. **Fixed
  on 2026-12-24** (step D): `not_on_macos` in `config/use_case_rules.yaml` ranks Macs after every
  Windows computer for CAD, and a customer who asks for Apple is told why.
- A product with no spec at the recommended level gets only the short template ("A good fit for
  video editing.") and the note.
