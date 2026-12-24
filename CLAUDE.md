# Project: AI-Powered Hardware Recommendation Assistant

## 1. Objective

My goal is to learn and gain practical experience in the responsibilities and tasks of a **Forward Deployed Engineer (FDE)**.

I have over 16 years of experience as a Software Engineer, and I want to transition my career into a Forward Deployed Engineer role.

I intend to use this project as a hands-on learning experience to understand how to identify real-world business problems, design AI-powered solutions, integrate AI models with existing systems, and deliver practical solutions that address users' needs.

## 2. Problem Statement

Many customers want to purchase electronic devices, such as desktop computers, laptops, and other similar products, for different purposes, including:

- Software development and programming.
- Playing video games.
- Video recording and editing.
- Graphic design and other resource-intensive activities.

However, many customers do not have sufficient technical knowledge to determine the hardware specifications that best suit their intended use cases.

As a result, they spend hours or even days researching products, comparing hardware specifications, reading reviews, and trying to identify the most suitable device.

This process is often time-consuming, confusing, and frustrating. It can eventually lead to delayed purchasing decisions or even abandoned purchases.

## 3. Proposed Solution

Develop an **AI-powered Hardware Recommendation Assistant** integrated into an existing e-commerce store application.

The assistant will interact with customers through a conversational chat interface.

The interaction will follow this general workflow:

1. The customer starts a conversation with the AI assistant.
2. The assistant asks questions to understand the customer's intended activities and usage scenarios.
3. The customer describes their requirements, preferences, and budget.
4. The AI assistant analyzes the requirements and identifies the appropriate hardware specifications.
5. The assistant searches the store's product catalog and recommends the most suitable available devices.
6. The assistant explains why each recommended product is suitable for the customer's needs.

The primary goal is to simplify the purchasing decision by translating non-technical user requirements into technical hardware specifications and matching them with actual products available in the store.

## 4. Initial Requirements

The initial phase of the project will focus on the following areas:

### 4.1. Open-Source LLM Research and Selection

Research and identify a suitable open-source Large Language Model (LLM) for this use case.

The selected model should:

- Support both Arabic and English.
- Understand conversational user inputs in both languages.
- Be capable of identifying user requirements through interactive conversations.
- Understand technical hardware terminology and specifications.
- Be suitable for integration into an AI-powered application.
- Be deployable locally or on cloud infrastructure.

### 4.2. Store Database Design and Integration

Design and implement a database representing the e-commerce store and its available products.

The database should contain relevant product information, including:

- Product name and category.
- Manufacturer and model.
- CPU specifications.
- GPU specifications.
- RAM capacity and type.
- Storage capacity and type.
- Display specifications.
- Other relevant hardware specifications.
- Product price and availability.
- Product descriptions and images.

The database should provide the AI assistant with reliable and up-to-date product information to support its recommendations.

### 4.3. LLM Training and User Query Understanding

Prepare the language model to understand and handle the types of questions and requirements customers may provide.

This includes:

- Identifying common customer use cases.
- Preparing representative user questions in Arabic and English.
- Understanding non-technical descriptions of hardware requirements.
- Mapping user activities to the corresponding hardware specifications.
- Handling follow-up questions and clarification requests.
- Understanding budget constraints and customer preferences.

The objective is to enable the assistant to translate natural-language requirements into structured technical requirements that can be used to search and recommend products from the store database.

## 5. Expected Outcome

Build a functional AI-powered recommendation assistant that demonstrates the complete process of:

**Understanding user needs → Translating them into technical requirements → Searching the product catalog → Recommending suitable products → Explaining recommendations.**

The project will also serve as a practical learning environment for developing the technical, architectural, and problem-solving skills required for a Forward Deployed Engineer role.

## 6. Project Constraints and Learning Principles

This project is primarily intended for **educational, training, and hands-on learning purposes**, rather than commercial production.

All architectural decisions, technology selections, and implementation recommendations must respect the following constraints:

### 6.1. Open-Source and Free Technologies

- Every component, framework, library, tool, and technology used in this project must be open-source and free to use.
- Avoid paid services, commercial licenses, subscriptions, and proprietary platforms.
- Prefer well-established open-source technologies with active communities and good documentation.
- If multiple alternatives are available, prioritize the most suitable free and open-source option.

### 6.2. Local Development and Deployment

- The entire application should be developed and deployed on my local machine.
- The solution should not depend on paid cloud infrastructure or external commercial services.
- Prefer locally hosted LLMs and locally managed databases.
- All components should be capable of running in a local development environment, preferably using Docker and Docker Compose where appropriate.

### 6.3. External Deployment (If Required)

If any component requires deployment outside my local machine, the following conditions must apply:

- The deployment solution must be free.
- The underlying technology and deployment tools must be open-source.
- Free hosting options or self-hosted infrastructure should be preferred.
- No paid cloud services, subscriptions, or usage-based APIs should be introduced.

Any proposed external deployment must clearly identify its limitations, resource requirements, and potential costs. Do not assume that a free-tier service will remain free indefinitely.

### 6.4. Learning-Oriented Implementation

Since this project is also intended to help me transition from Software Engineering to a Forward Deployed Engineer role:

- Explain the purpose of each component and why it is needed.
- Explain architectural decisions and discuss alternative approaches.
- Prefer practical, hands-on implementation over theoretical explanations alone.
- Introduce technologies progressively, without unnecessary complexity.
- Help me understand how different components integrate and communicate with each other.
- Follow industry best practices while keeping the solution manageable for a learning project.

**Important:** Never recommend a paid or proprietary component without first explaining why it might be necessary and identifying a suitable free and open-source alternative. The default assumption must always be that the project runs entirely locally at zero cost.

# Mandatory Project Guidance and Recommendations

Before starting any new task, implementation, architectural design, or technology selection, you MUST review and follow the recommendations documented in `fde_project_recommendations.md`, imported here so it loads automatically in every session:

@fde_project_recommendations.md

This document contains important architectural principles, technical recommendations, learning objectives, and project constraints. Treat it as a mandatory reference throughout the entire project lifecycle.

## Key Rules to Follow

1. **LLM Selection and Training**
   - Do not train an LLM from scratch.
   - Start with an existing free and open-source multilingual model.
   - Prefer local model execution.
   - Start with prompt engineering and structured outputs.
   - Introduce RAG only when there is a clear business or technical benefit.
   - Consider fine-tuning only when justified by evaluation results.

2. **Separation of Responsibilities**
   - Use the LLM for conversational interactions, understanding customer requirements, extracting structured information, and answering questions about the shown products from facts written by code (ADR-0007).
   - Recommendation explanations are written by code from reviewed sentences (`config/benefits.yaml`) and database values. Changed on 2026-12-23 after measurement: model explanations were generic, contradictory, or promised performance the catalog cannot support (ADR-0004, update).
   - Use backend business logic for product filtering, hardware suitability validation, budget constraints, and recommendation rules.
   - The product database must remain the single source of truth for product names, specifications, prices, and availability.
   - Never allow the LLM to invent products or product information.

3. **Architecture and Design**
   - Follow the recommended high-level architecture in `fde_project_recommendations.md`.
   - Keep components loosely coupled and maintainable.
   - Prefer simple solutions over unnecessary complexity.
   - Document significant architectural decisions using Architecture Decision Records (ADRs).

4. **FDE Learning Objectives**
   - Approach every task as a Forward Deployed Engineer, not simply as a software developer.
   - Understand the business problem before implementing a technical solution.
   - Explain the reasoning behind architectural and technology decisions.
   - Discuss alternatives and trade-offs.
   - Prefer practical, incremental implementation.
   - Help me understand why a solution is needed, not just how to implement it.

5. **MVP Scope**
   - Keep the first version small and demonstrable.
   - Prioritize the core conversational recommendation workflow.
   - Do not introduce features outside the agreed MVP scope without discussing their value first.

6. **Testing and Evaluation**
   - Use `docs/phase-0-discovery/sample-messages.md` as the initial customer conversation evaluation dataset.
   - Expand the dataset as new scenarios are discovered.
   - Validate recommendation accuracy, product data integrity, language consistency, and conversational behavior.
   - Do not claim that the assistant meets evaluation targets without actual test results.

7. **Technology and Deployment Constraints**
   - All components must be free and open-source.
   - Development and deployment must run locally by default.
   - Do not introduce paid APIs, subscriptions, or commercial cloud dependencies.
   - Any proposed external deployment must also be free and open-source.
   - Check software licenses and actual free-tier limitations before recommending a technology.

8. **Hardware-Aware Decisions**
   - Do not select an LLM or infrastructure before considering the available development machine hardware.
   - Evaluate CPU, RAM, GPU, VRAM, and storage requirements.
   - Prefer practical models and configurations that can run on the available hardware.

9. **Target Market and Locale**
   - The project will be delivered in the **United Arab Emirates (UAE)**.
   - All prices, budgets, and currency handling use **AED (UAE dirham)**.
   - When a customer states a budget in another currency (for example USD or EGP), convert it to AED using a fixed rate stored in configuration, and tell the customer the converted value.
   - Expect Gulf/Emirati Arabic, Modern Standard Arabic, other Arabic dialects common among UAE residents, and English, including Arabic/English mixing.
   - UAE VAT is 5%. Treat catalog prices as VAT-inclusive consumer prices unless a later decision states otherwise.

## Project Documents

- `fde_project_recommendations.md`: mandatory recommendations (imported above).
- `docs/phase-0-discovery/problem-brief.md`: customer, personas, scope, success criteria.
- `docs/phase-0-discovery/sample-messages.md`: initial evaluation dataset.
- `docs/adr/`: Architecture Decision Records. ADR-0001 covers the local LLM runtime and the development machine hardware.

## Mentoring Mode

- Guide the project step by step, one phase at a time. Do not generate the entire solution at once.
- Give me hands-on tasks; I write the main code and documents, and you review them as a senior FDE would.
- Write code or documents yourself only when I ask, and explain the reasoning behind them.
- At the end of each phase, list the exit criteria and confirm them before moving to the next phase.

## Working Instructions

- Review the relevant project documentation before making decisions.
- If a proposed implementation conflicts with these recommendations, explain the conflict and propose an alternative.
- Do not silently introduce paid or proprietary dependencies.
- Do not skip architectural analysis and move directly to coding when a task requires design decisions.
- Implement incrementally and validate each stage before proceeding.
- Keep documentation synchronized with actual implementation decisions.
- If a recommendation needs to change, explain why and update the relevant documentation rather than silently ignoring it.

**Final Principle:**

Always prioritize learning, architectural understanding, reliable AI integration, and practical FDE skills over simply completing implementation tasks as quickly as possible.
