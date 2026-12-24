# Phase 0: Problem Brief

## 1. Customer and Business

### Who is the customer (the store)?

For the initial MVP, the customer will be a **simulated online electronics store** created specifically for this learning project.

- **Business type:** Online electronics and computer hardware retailer.
- **Size:** Small to medium-sized e-commerce store (simulated).
- **Market:** UAE consumer electronics and computer hardware market.
- **Languages:** Arabic (Gulf/Emirati, Modern Standard Arabic, and other dialects common among UAE residents, such as Egyptian) and English.
- **Currency:** AED (UAE dirham). All catalog prices are VAT-inclusive consumer prices (UAE VAT is 5%).
- **Channels:** Web-based e-commerce application with an integrated AI chat assistant.
- **Product categories:** The catalog may contain desktop computers, laptops, processors, graphics cards, RAM, storage devices, monitors, and accessories. **In Version 1, the assistant recommends complete laptops and desktop computers only.**

The store and its product catalog will initially be simulated using realistic sample data. The architecture should allow integration with a real e-commerce platform in the future.

### What business problem costs them money today?

Customers often struggle to identify the right computer or electronic device for their specific needs because they lack sufficient technical knowledge.

This creates several business problems:

- **Abandoned purchases:** Customers postpone or abandon purchases because they cannot confidently select the right product.
- **Lost sales opportunities:** Customers may leave the store and purchase from competitors after spending too much time researching.
- **Customer support workload:** Support teams spend considerable time answering repetitive questions about hardware specifications and product compatibility.
- **Poor purchasing decisions:** Customers may purchase unsuitable devices, potentially resulting in returns, complaints, and reduced customer satisfaction.

### How would they measure success?

The initial solution will focus on three measurable business metrics:

1. **Recommendation Conversion Rate:** Percentage of users who purchase a product after receiving AI recommendations.
2. **Recommendation Relevance:** Percentage of recommendations considered suitable for the customer's stated requirements.
3. **Decision Time:** Average time required for a customer to identify a suitable product.

Since the initial store is simulated, these metrics will initially be evaluated using test scenarios and simulated customer interactions rather than actual sales data. The following measurable proxies are used in Version 1:

| Business metric | Version 1 proxy (measurable in the mock store) |
|---|---|
| Conversion rate | **Engagement rate:** percentage of conversations in which the customer clicks a recommended product or adds it to the cart. |
| Recommendation relevance | **Rule-based relevance:** a recommendation is relevant when the product passes the suitability rules for the stated use cases, is within the budget rule (see §4, criterion 9), and is in stock. Relevance is decided by rules, not by opinion. |
| Decision time | **Turns to first valid recommendation:** number of customer messages before the assistant shows at least one relevant product. |

---

## 2. End-User Personas

| Persona | Technical Level | Language | Budget | Goal |
|---|---|---|---|---|
| Casual User / Student | Beginner | Arabic / English | Low to Medium (about 1,500–3,500 AED) | Purchase a laptop for browsing, studying, office applications, and everyday use. |
| Software Developer | Intermediate / Advanced | Arabic / English | Medium to High (about 4,000–9,000 AED) | Find a laptop or desktop suitable for programming, IDEs, Docker, virtual machines, and development environments. |
| Gaming Enthusiast | Intermediate | Arabic / English | Medium to High (about 4,000–12,000 AED) | Purchase a computer capable of running modern video games with suitable graphics quality and performance. |
| Content Creator | Beginner / Intermediate | Arabic / English | Medium to High (about 5,000–15,000 AED) | Find a computer suitable for video editing, recording, graphic design, and content creation. |

Budget ranges are initial assumptions for the UAE market and will be refined when the sample catalog is built.

The assistant should adapt its questions and explanations according to the user's technical knowledge.

For example, it should not ask a non-technical user to specify CPU generations or GPU models. Instead, it should ask about the applications, games, and activities they intend to use.

---

## 3. Top Use Cases

### In Scope (Version 1)

1. **Conversational Requirement Gathering**
   - Understand the customer's intended activities and use cases.
   - Ask relevant follow-up questions to clarify requirements.
   - Identify budget constraints and preferences.
   - Support Arabic and English conversations.

2. **Hardware Requirement Analysis**
   - Translate user activities into technical hardware requirements.
   - Identify suitable CPU, GPU, RAM, storage, and other specifications.
   - Distinguish between minimum and recommended specifications.

3. **Product Search and Recommendations**
   - Search the store's product catalog.
   - Recommend products based on the customer's requirements and budget.
   - Return only products that actually exist in the database.
   - Consider product availability and pricing.

4. **Recommendation Explanation**
   - Explain why a particular product is suitable.
   - Compare recommended products.
   - Highlight advantages and limitations.
   - Explain potential compromises when the customer's budget is limited.

5. **Multilingual Support**
   - Understand Arabic and English inputs.
   - Respond in the language used by the customer.
   - Handle technical terminology in both languages.

6. **Contextual Conversations**
   - Maintain conversation context.
   - Understand follow-up questions.
   - Allow users to modify their requirements without restarting the conversation.

### Out of Scope (Version 1)

- Processing actual payments or completing purchases.
- Order tracking and delivery management.
- Integration with real payment gateways.
- Voice-based interactions.
- Image recognition and product identification from uploaded images.
- Real-time price comparison with external stores.
- Personalized recommendations based on customer purchase history.
- Automatic product inventory management.
- Fine-tuning or training an LLM from scratch.

These capabilities may be considered in future versions.

### Scope Handling Rule

Every customer message is classified into one of three scope values:

| Scope | Meaning | Assistant behavior |
|---|---|---|
| `in_scope` | A request to choose a laptop or desktop, even if vague ("I want a computer"). | Continue the conversation and ask follow-up questions. |
| `out_of_scope` | A clear request the assistant does not handle in V1: off-topic questions, products not sold (phones, printers), components only, order tracking, technical support, payments, price matching, or manipulation attempts. | Say politely that this request is not in the assistant's scope, redirect to the right store channel where one exists, and offer help choosing a computer. |
| `unclear` | No request can be extracted (random text, emojis only, greeting only). | Say what the assistant can help with and ask what the customer needs. |

Rules:

- A vague purchase request is `in_scope`, not `out_of_scope`. Rejecting a real customer is a lost sale; a follow-up question costs one turn.
- A message that mixes an in-scope and an out-of-scope request is `in_scope`. The assistant handles the computer request and briefly mentions that the other item is not available.
- Out-of-scope and unclear replies are fixed templates (Arabic and English) chosen by backend code from the scope and reason. They are not generated by the LLM, so they are fast, consistent, and safe from prompt injection.

### Clarification Rule (decided 2026-12-14)

When an in-scope request lacks information, the assistant asks for it in the chat. The customer answers by typing freely, in their own words; there are no quick-reply buttons, because typing keeps the conversation natural.

| Missing information | Behavior |
|---|---|
| Use case ("what will you use it for?") | **Blocking.** Ask before recommending. Without it, needs cannot be mapped to hardware. |
| Budget | **Blocking.** Ask before recommending. Without it, products cannot be filtered. |
| Device type (laptop or desktop) | **Asked, not blocking.** If the customer has no preference, show both. |
| Other preferences (brand, weight, battery, screen) | **Not asked.** Used only when the customer mentions them. |

Rules:

- Backend code decides *what* to ask, from the extraction's `missing_info` field. The LLM only reads the customer's answer.
- Questions are fixed templates in Arabic and English, chosen by code, in the customer's reply language. Several missing items are asked together in one message, at most two items per message.
- At most two rounds of clarifying questions. After that, the assistant recommends with stated assumptions. An assumption never invents a value: without a budget there is no price limit, and the reply says so (see decision #9).
- An answer such as "I don't know" or "any" is recorded as "asked, no preference" and is never asked again. A budget that was skipped, not declined, is asked once more together with the device type (2026-12-24).
- A new answer replaces an earlier value; a missing value never erases a known one.
- Implemented in Phase 5 (conversation state and orchestration); Phase 1 already provides `missing_info`.

---

## 4. Success Criteria for the Assistant

The assistant will be considered successful when it meets the following functional and quality criteria:

1. **Requirement Understanding:** Correctly identifies the customer's intended activities, budget, and preferences through a conversational interaction.

2. **Relevant Recommendations:** Recommends products that match the customer's requirements and budget.

3. **Data Accuracy:** Never invents product names, specifications, prices, or availability. All product information must come from the store database.

4. **Conversational Experience:** Asks relevant follow-up questions when the customer's requirements are incomplete or ambiguous.

5. **Multilingual Support:** Understands and responds in Arabic and English.

6. **Explainability:** Provides understandable explanations of why each product is recommended.

7. **Performance:** Streams responses so the customer sees the first words within **10 seconds** (time to first token). The total time for a full recommendation will be measured in Phase 1 on the development machine (CPU-only, see ADR-0001) before a target is set.

   **Measured in Phase 6 (2026-12-19):** not met on the CPU-only development machine. The first real words arrive after 16.3 s on average (25.3 s at most); 0 of 39 messages were within 10 s. Targets for CPU-only hardware: see decision #11. The 10-second target remains for a machine with a GPU, not yet measured.

8. **Context Awareness:** Maintains the conversation context when customers modify their requirements or ask follow-up questions.

9. **Budget Awareness:** Recommends products within the customer's budget. As an exception, it may show **at most one** over-budget product when no in-budget product fits, or when the customer asks for alternatives. That product must be clearly labeled as over budget and must cost no more than **15% above** the budget. Budgets stated in another currency are converted to AED, and the converted value is shown to the customer.

10. **Graceful Failure:** Clearly communicates when no suitable product is available instead of generating unsupported recommendations.

### Initial Evaluation Targets

- At least 85% rule-based recommendation relevance (as defined in §1) across a predefined test dataset.
- 100% product existence validation against the store database.
- 100% price and availability consistency with the store database.
- 100% response language consistency with the customer's language (see the language rule below).
- At least 90% successful completion of predefined conversational scenarios.

These are initial engineering targets (hypotheses) that will be validated and refined during testing.

### Language Rule

- The assistant replies in the language of the customer's **latest** message.
- English message: reply in English.
- Message mainly in Arabic script, even with English technical terms (for example "عايز لابتوب mostly browsing"): reply in Arabic. Technical terms such as RAM, SSD, and GPU may stay in English.
- Arabizi (Arabic written in Latin letters, for example "3ayez laptop"): reply in Arabic. This is an initial decision to validate with test users.

---

## 5. Constraints

### 5.1. Technology and Cost

- All technologies, frameworks, libraries, and tools must be free and open-source.
- No paid APIs, commercial LLM services, or subscription-based platforms.
- Prefer locally hosted open-source LLMs.
- Use local databases and locally deployed infrastructure.
- Docker and Docker Compose should be considered for managing application components.
- Any external deployment must use free and open-source solutions without hidden or recurring costs.

### 5.2. Hardware

- The application must run on my personal development machine.
- The architecture should be lightweight and suitable for local development.
- LLM selection must consider available CPU, RAM, and GPU resources.
- Prefer quantized models when necessary to reduce hardware requirements.

The development machine hardware is documented in ADR-0001 (`docs/adr/0001-local-llm-runtime-on-cpu-only-laptop.md`): Intel Core i7-8550U, 8 GB RAM, no discrete GPU. This limits Version 1 to small quantized models (about 1.5B–4B parameters) running on the CPU.

### 5.3. Privacy and Security

- Customer conversations and application data should remain locally stored.
- No customer data should be sent to external AI services.
- Database access must be controlled through the backend.
- The LLM should not have unrestricted direct access to the database.

### 5.4. Languages

- Full support for Arabic and English.
- Arabic right-to-left (RTL) support in the chat interface.
- The selected LLM must demonstrate acceptable performance in both languages.

### 5.5. Performance

- Optimize the system for acceptable response times on local hardware.
- Avoid unnecessary LLM calls.
- Use structured outputs where appropriate.
- Keep product information retrieval separate from language generation.

### 5.6. Learning Requirements

This is a hands-on training project intended to develop Forward Deployed Engineer skills.

Therefore:

- Every major architectural component must have a clear learning purpose.
- Explain the reasoning behind technology and architecture choices.
- Introduce technologies progressively.
- Prefer simple, maintainable solutions over unnecessary complexity.
- Follow software engineering and AI engineering best practices.
- Document important architectural decisions using Architecture Decision Records (ADRs).

---

## 6. Risks and Open Questions

### Technical Risks

1. **LLM Hardware Requirements**
   - Can an open-source multilingual LLM run efficiently on the available local hardware?
   - Should inference use CPU, GPU, or a combination?

2. **Arabic Language Quality**
   - Which open-source models provide sufficiently accurate Arabic understanding and generation?
   - How should Arabic dialects and technical terminology be handled?

3. **Recommendation Accuracy**
   - How can we ensure that the recommended hardware actually meets the requirements of the customer's activities?
   - Should hardware compatibility and recommendation rules be handled through deterministic business logic rather than relying entirely on the LLM?

4. **Product Data Quality**
   - How will product specifications be collected, structured, validated, and maintained?
   - How can we prevent incomplete or inconsistent product information from affecting recommendations?

5. **LLM Hallucinations**
   - How can we prevent the model from generating nonexistent products or incorrect hardware specifications?
   - How can we enforce structured and database-grounded responses?

6. **Local Performance**
   - Will local hardware support acceptable response times when handling multiple LLM interactions?
   - What optimizations will be required?

### Business and Product Decisions (Version 1)

| # | Question | Version 1 decision |
|---|---|---|
| 1 | Complete computers only, or individual components too? | Complete laptops and desktops only. Components are deferred. |
| 2 | Compatibility checking between components? | No. Not needed while only complete computers are recommended. |
| 3 | Can customers compare recommended products? | Yes. Comparison is part of use case 4. |
| 4 | Explain technical concepts to non-technical users? | Yes, in simple terms and only when relevant to the decision. |
| 5 | Prioritize price, performance, or balance? | Balanced by default. The customer can change the priority during the conversation. |
| 6 | How does the customer give missing details (device type, budget)? | By typing freely in the chat; no quick-reply buttons. See the Clarification Rule in §3. |
| 7 | Which exchange rates convert budgets to AED? | Fixed rates in `config/use_case_rules.yaml`: USD 3.6725 (peg), 1 AED = 14 EGP (decided 2026-12-16, to be reviewed periodically). A currency without a rate is not guessed: the assistant asks for an AED amount. |
| 8 | What if no product fits the lowest persona budget (1,500 AED student; the cheapest product is 1,599 AED)? | No catalog change. The over-budget rule (§4, criterion 9) shows one clearly labeled product up to 15% over budget. Implemented in Phase 4. |
| 9 | What does the assistant assume when the customer does not give a budget? | No price limit, stated in the reply ("You didn't give a budget, so I haven't set a price limit"). An invented default budget would be a guess the customer never made (decided 2026-12-17, Phase 5). |
| 10 | When does a new message replace the earlier use cases? | Always, unless it adds to them ("also", "كمان"); "one more" / "واحد كمان" is a new request. Found in the project owner's test sessions (2026-12-17); see ADR-0004. |
| 11 | What response time is acceptable on the CPU-only development machine? | A progress sign at once (typing indicator with a seconds counter); the first real words (question or product cards) within **30 s**; the complete recommendation within **60 s**. Set from Phase 6 measurements (16.3 s / 25.3 s average / maximum to first words, 27.8 s / 46.8 s to the complete answer). The explanation is never streamed before it is checked. See ADR-0005. |

### Remaining Open Questions

1. Should Arabizi messages receive Arabic or English replies? (Initial decision: Arabic. Validate with test users.)
2. Should the assistant ask about delivery or warranty preferences, or leave them to the store pages?
3. **"AI work" (backlog, found 2026-12-19).** The use-case list has no AI category, so "AI work" is read as programming, which does not value a graphics card. That is right for customers who use online AI tools, and wrong for those who run or train models on the laptop (an NVIDIA GPU and 32 GB RAM matter). Version 1 states the reading in the reply ("I looked for: laptops for programming") so the customer can correct it. Options if real customers ask often: (a) a clarifying question, "Will you run AI models on the laptop itself, or use online AI tools?" (phrase rule and template, small); (b) a new `ai_ml` use case with GPU rules (rules, extraction prompt and evaluation change, large). Decide with usage data.

### Initial Assumptions

For Version 1, the following decisions will be used unless changed later:

- Start with laptops and desktop computers.
- Use a simulated UAE electronics store and product catalog, priced in AED (VAT-inclusive).
- Support Arabic and English.
- Use a locally hosted open-source LLM.
- Use a database as the authoritative source for product information.
- Use deterministic backend logic for product filtering and hardware validation wherever possible.
- Use the LLM primarily for conversational interaction, requirement extraction, and recommendation explanations.

The unresolved questions will be addressed progressively as the project architecture evolves.