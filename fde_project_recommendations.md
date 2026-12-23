# Recommendations for the AI-Powered Hardware Recommendation Assistant

These recommendations are intended to guide the project before moving into architecture and implementation. The project is a hands-on learning exercise for transitioning from Software Engineering to a Forward Deployed Engineer (FDE) role.

## 1. Start Without Training or Fine-Tuning an LLM

Do not train an LLM from scratch in the initial version.

Instead:

- Select an existing free and open-source model that supports Arabic and English.
- Run the model locally.
- Start with prompt engineering and structured outputs.
- Use retrieval-augmented generation (RAG) only where it provides a clear benefit, such as retrieving trusted hardware knowledge or product documentation.
- Evaluate the model against a small set of realistic Arabic and English conversations.
- Consider fine-tuning only later, if evaluation demonstrates a specific capability gap that prompting and retrieval cannot address.

**Why:** This keeps the initial project manageable, avoids unnecessary compute requirements, and provides practical experience integrating and evaluating LLMs in a real application.

## 2. Keep Product Truth and Recommendation Logic Outside the LLM

The LLM should not be the authority on which products exist, their prices, their stock status, or their exact specifications.

Use the database as the authoritative source for store product information. Use backend code for filtering, validation, and deterministic business rules.

The LLM should primarily:

- Understand the customer's conversational input.
- Ask relevant follow-up questions.
- Extract requirements into a structured format.
- Explain the results returned by the backend in clear language. (Changed on 2026-12-23: code now writes this from reviewed sentences, see the update in ADR-0004.)

The backend should:

- Validate the extracted requirements.
- Apply budget and product-availability filters.
- Apply hardware suitability rules.
- Retrieve matching products from the catalog.
- Validate product details before they are shown to the customer.

This separation reduces hallucinations and makes recommendations easier to test and explain.

## 3. Suggested High-Level Architecture

A possible initial interaction flow is:

1. The customer starts a conversation in Arabic or English.
2. The LLM interprets the request and identifies missing information.
3. The assistant asks follow-up questions when necessary.
4. The LLM returns structured requirements, such as intended use, budget, preferred form factor, and performance expectations.
5. The backend validates those requirements and applies deterministic rules.
6. The backend searches the product database and returns matching products.
7. The LLM explains why the returned products match the customer's needs.
8. The application displays product information obtained from the database.

### Architecture Overview

```text
Customer
   |
   v
Chat Interface (Arabic / English)
   |
   v
Backend Conversation Orchestrator
   |
   +----------------------+
   |                      |
   v                      v
Local Open-Source LLM   Conversation State
   |
   v
Structured Requirements
   |
   v
Backend Validation and Recommendation Rules
   |
   v
Product Catalog Database
   |
   v
Validated Product Results
   |
   v
LLM Recommendation Explanation
   |
   v
Customer
```

This is a conceptual flow, not a final technology or deployment decision. The detailed architecture should be developed after checking the local machine's hardware and evaluating candidate models.

## 4. Build an FDE-Style Solution, Not Just a Chatbot

Treat the project as an end-to-end customer problem-solving exercise.

Practice the following workflow:

1. Understand the customer's business and operational problem.
2. Identify user personas, workflows, and measurable outcomes.
3. Gather and clarify requirements.
4. Inspect and understand the available product data.
5. Identify technical constraints and risks.
6. Evaluate technology options and document decisions.
7. Build a small working prototype.
8. Deploy it locally and demonstrate it to users.
9. Test it using realistic customer scenarios.
10. Measure recommendation quality and identify improvements.

For each major implementation step, document:

- The problem being solved.
- The options considered.
- The selected approach and why it was selected.
- The trade-offs and limitations.
- How the implementation will be tested.

Use Architecture Decision Records (ADRs) to capture important technical decisions.

## 5. Keep Version 1 Small and Demonstrable

Avoid implementing every possible feature in the first version.

A practical MVP should include:

- A simulated electronics store and a realistic sample product catalog.
- A simple web-based chat interface.
- Arabic and English conversation support.
- Requirement gathering through follow-up questions.
- Structured requirement extraction.
- Backend-based product filtering and suitability checks.
- Recommendations with explanations grounded in database records.
- A small evaluation dataset containing predefined customer scenarios.

Defer payments, order management, voice interaction, external-store comparisons, purchase-history personalization, and fine-tuning until the core experience works reliably.

## 6. Evaluate the Assistant With Test Scenarios

Create a repeatable test dataset before making broad claims about recommendation quality.

Include scenarios such as:

- A student looking for an affordable laptop.
- A software developer using IDEs, Docker, and virtual machines.
- A gamer with a defined budget and performance expectations.
- A video editor working with high-resolution footage.
- A customer who does not know technical hardware terminology.
- A customer whose budget is too low for the requested performance.
- A customer whose requirements are incomplete or contradictory.
- A customer for whom no suitable in-stock product exists.

For each scenario, define the expected requirements, acceptable product matches, and expected assistant behavior.

Measure at least:

- Whether the assistant extracted the user's requirements correctly.
- Whether every recommended product exists in the database.
- Whether price and availability match the database.
- Whether the product meets the defined suitability rules.
- Whether the assistant asks for clarification when needed.
- Whether the response uses the customer's language.

Treat numerical success targets as hypotheses until they have been measured against this test set.

## 7. Confirm Local Hardware Before Selecting an LLM

Before choosing a model or finalizing the architecture, record the development machine's:

- CPU model.
- Installed RAM.
- GPU model, if available.
- GPU memory (VRAM), if available.
- Operating system.
- Available disk space.

Use this information to compare candidate open-source models and their quantized versions. Test actual inference speed and Arabic/English quality on the local machine rather than relying only on published benchmarks.

## 8. Keep the Zero-Cost and Open-Source Constraint

The project must remain suitable for free, local development and deployment.

- Prefer open-source frameworks, libraries, databases, and tools.
- Run the LLM locally wherever practical.
- Do not depend on paid APIs or subscription services.
- Do not send customer data to external AI services.
- If external deployment is later considered, verify that the hosting option is genuinely free for the intended usage and identify its limits.
- Do not assume that a free tier will remain free indefinitely.
- Document any licensing restrictions and distinguish open-source software from source-available or free-of-charge proprietary services.

## 9. Recommended Next Steps

Proceed in this order:

1. Record the development machine's hardware specifications.
2. Define the first version's exact product scope: laptops and desktops, or individual components as well.
3. Create a small but realistic product catalog with complete and validated specifications.
4. Define the structured customer-requirements schema.
5. Research and test a shortlist of local open-source Arabic/English LLMs.
6. Build a small proof of concept for requirement extraction.
7. Implement deterministic product filtering and validation.
8. Connect the conversation flow to the product catalog.
9. Build the chat interface and demonstrate complete user scenarios.
10. Evaluate the results and document lessons learned.

## Final Guiding Principle

**Use the LLM to understand and communicate; use trusted data and deterministic backend logic to make and validate product decisions.**

The goal is not merely to build a chatbot. The goal is to demonstrate the complete FDE workflow: understanding a real customer problem, designing a constrained solution, integrating AI with existing systems and data, deploying a working prototype, and validating its business value.
