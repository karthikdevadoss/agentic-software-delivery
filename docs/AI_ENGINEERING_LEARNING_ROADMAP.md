# AI engineering interview preparation roadmap

Updated 2026-12-14. Public educational roadmap. No private employer details, personal commercial information, or unsupported implementation claims. 

## Goal and role priorities
Primary goal is clearing interviews and securing an English-speaking AI-focused job as soon as possible. Focus on Germany (Berlin or remote) and eligible remote roles. Target Applied AI Engineer, AI Application Engineer, Agentic AI Engineer, Forward Deployed AI Engineer (top priority), AI Enablement Engineer/Lead (top priority), AI Platform Engineer, AI Foundations, AI Solutions Architect, and AI Technical Lead. Do not target traditional backend/full-stack positions or ML research. Apply concurrently with preparation. Strong AI knowledge, a demonstrable personal platform, enterprise senior software engineering experience and Agile/Scrum knowledge are the principal selling points. Interview readiness, not exhaustive training for future job performance, determines depth.

## Phases
1. Section 0 / Phase 1: complete first-round screening and high-level technical discussion readiness, including experience mapping, interesting factual stories and role-specific positioning from the beginning. Target two intensive days, subject to mastery. Cover broad vocabulary, requirements, architecture, trade-offs, production, business and communication. No unnecessary source-code walkthroughs or implementation exercises. Some first rounds may nevertheless require coding or deeper expertise.
2. Phase 2 (approximately days 3–6): deepen verified project architecture, experience stories and technical explanations. Validate actual contributions, inspect relevant source where needed, prepare role-specific factual CV narratives.
3. Phase 3 (approximately days 7–14): selective hands-on depth, failure tests, system design, coding if required, take-home tasks and mock interviews. Improve the platform only where interview value warrants it. Overall 7–14 day target, not a guarantee of mastery or hiring.

## Section 0 complete syllabus
### 0.1 Computing and software fundamentals
Hardware CPU GPU RAM storage networking; OS processes threads runtimes; concurrency parallelism async; latency throughput capacity bottlenecks; local/remote execution; application execution vs model inference.
### 0.2 Business and technical requirements
Customers clients end users; business problem vs requirement; functional/non-functional requirements; discovery clarification; constraints feasibility; architecture vs design vs implementation; acceptance criteria success measures; interpreting ambiguous questions.
### 0.3 Traditional software engineering architecture
Frontend backend middleware APIs; monolith modular microservices; REST GraphQL orchestration; SQL NoSQL caching persistence; Kafka SQS events; sync/async; transactions consistency idempotency retries; modernization and trade-offs. Limit to relevant career scope, not deep Java/Spring/SQL internals.
### 0.4 Infrastructure deployment and operations
Servers VMs containers Docker; on-prem/cloud/serverless; AWS Lambda Fargate API Gateway; Kubernetes pods workers orchestration; CI/CD environments; horizontal/vertical scaling; load balancing queues rate limits backpressure; availability reliability disaster recovery; authentication authorization security; monitoring troubleshooting support.
### 0.5 AI fundamentals
AI ML deep learning neural networks; models parameters weights transformers; training fine-tuning inference; tokens context windows reasoning; LLMs embeddings multimodal; hosted self-hosted open-weight models; provider ecosystems; hallucinations limitations; model selection cost quality performance; when AI is appropriate.
### 0.6 Data and context engineering
Structured/unstructured data; sources ingestion cleaning transformation quality; prompts vs context engineering; chunking metadata embeddings indexing; vector databases similarity; RAG hybrid search reranking; freshness incremental updates; access-aware retrieval isolation; enterprise knowledge management; prompting vs RAG vs fine-tuning.
### 0.7 AI applications agents workflows
Application vs agent vs platform; harness loop tool calling; structured outputs model-driven execution; deterministic vs agentic workflows; orchestration multi-agent; MCP tools skills reusable instructions; LangGraph LangChain Pydantic AI; Spring AI LangChain4j; workflow state checkpoints durability; human approval failures retries recovery; deployment scaling.
### 0.8 Voice AI and customer solutions
End-to-end voice agent architecture; speech-to-text LLM text-to-speech; telephony streaming latency; context interruptions; tool execution integrations; appointment booking customer support; customer configuration privacy; cost limitations value.
### 0.9 Enterprise AI platform
Why shared platforms; Access Context Enablement Governance; gateways LiteLLM routing quotas; shared knowledge pipelines runtimes services; MCP gateways specialist agents self-service; multi-tenancy isolation; control vs execution plane; secure execution environments; scalability adoption.
### 0.10 AI governance quality reliability
Layered guardrails; prompt injection hallucination leakage; deterministic controls permissions sandboxing; approvals audit; eval datasets ground truth graders; retrieval agent model skill evals; benchmarking regression red teaming; logs metrics traces observability; event ledgers; usage token costs budgets; GDPR privacy responsible AI.
### 0.11 Business startup product management
Company creation vision mission strategy; market/competitor research; customer problems opportunities; product selection product-market fit; business models revenue; roadmap MVP prioritization; build vs buy; pricing subscriptions services; budgets expenses profitability; ROI TCO margins unit economics.
### 0.12 Sales marketing customer management
Segmentation target markets; leads qualification funnel conversion; channels positioning; discovery consulting technical presales proposals; onboarding integrations; expectations satisfaction support feedback retention growth; forward deployed engineering and customer value.
### 0.13 Organizational operations Agile AI transformation
Departments and end-to-end operations; Agile Scrum backlog prioritization stakeholder management; collaboration architecture discussions; pre/post AI workflows; AI-assisted development; automation opportunities; enablement adoption training; PoC pilot production rollout; productivity KPIs outcomes.
### 0.14 Career narrative and first-round stories
Introduction career progression AI transition; explain each experience end-to-end; interesting challenges, architecture choices, alternatives, failures, troubleshooting lessons; individual vs team contribution; strengths limitations role fit; first-round simulations across target roles.

## Experience mapping (public-safe categories)
- Enterprise energy software, pre-AI: senior engineer under an architect alongside peer senior engineers; participated in architecture meetings, did not hold architect title. Customer-facing business features, API integration, Java/Spring, REST/GraphQL, data, AWS, security and production operations. Do not assume formal ownership or leadership. No claim of SAP modernization.
- Enterprise energy AI: Java-based AI application and shared-platform exposure; triage, model API, retrieval, human approval and integration examples; exact platform-level responsibilities and tools must be clarified before asserting them.
- Personal agentic software delivery platform: primary portfolio. Map to actual Workbench, Ask Codebase, Triage, LangGraph workflows, local embeddings, gateway, tools, approval controls, evaluations, event ledger, usage and deployment. Inspect code before claiming exact behavior, persistence, security or production scale. Distinguish coding-assistant skills from runtime skills. AI-assisted development does not establish personal implementation mastery.
- Earlier enterprise career: developer/senior developer, healthcare/insurance/financial services; relevant business events, messaging, integration and batch processing only as confirmed. Agile/Scrum and stakeholder experience across career.
- CRM business experience: limited to basic AI transformation of development and sales teams; do not attribute broader startup, marketing, finance or executive ownership here.
- AI startup collaboration: primary reference for startup formation discussions, market research, product decisions, customer finding/handling, sales, marketing, commercial models, budgets and overall organizational strategy; involvement in voice-agent architecture design discussions. Distinguish discussions, participation and knowledge from implementation, formal ownership or realized commercial results. Confirm exact involvement as required. Public company offerings do not prove personal achievements.

## Mandatory learning and assessment contract
Every topic from the beginning must answer WHAT, WHY, HOW, WHERE in actual experience, WHAT MY CONTRIBUTION WAS, alternatives/trade-offs, deployment/failures/operations, business value and a concise interview answer. Start with an ordinary-language story rooted in an actual or clearly labelled hypothetical extension of a relevant project. Map business problem -> business requirement -> technical requirement -> architecture/design -> technology -> production operation -> value. Teach vocabulary before testing. Cover interesting factual stories as well as definitions. Ask for missing experience facts instead of assuming. Never imply architect title or inflate responsibilities. Distinguish implemented, contributed, discussed, observed, studied and proposed. A conceptual answer is legitimate without direct implementation if clearly described.

Assess each lesson with close plausible MCQ options, separate optional reasoning/comment fields for EVERY question (reasoning expected for mastery), scenario interpretation and verbal explanations. Correct guesses do not establish understanding. Include unfamiliar extensions of real project scenarios to test transfer, not memorization. Prioritize recognizing implicit business and technical requirements, especially context engineering, LangGraph deployment/scaling/failure and guardrails. No code tests in Section 0 unless imminent first-round requirements demand them. Track progress, diagnose mistakes strictly, remediate critical misconceptions; defer implementation gaps. Aim for 90% conceptual understanding, no critical misconceptions, credible experience-backed explanations and readiness for first-round discussions. Keep responses concise by default; expand only when requested. Existing Agile/Scrum knowledge should support communication and stakeholder answers, not consume unnecessary study time.

## Current checkpoint
Section 0.1: process vs thread understood; remote inference understood. Prior assessment exposed latency vs throughput, model vs execution engine, business data vs workflow state misconceptions. Remediation covered concurrency vs parallelism, BGE/FastEmbed/ONNX, bottlenecks, checkpoints, uncertain external side effects, idempotency, shared state and worker ownership. Seven-question reassessment pending: concurrent model calls, embedding stack, workflow progress persistence, PR creation crash before checkpoint, scaling workers, recovery on another worker, hosted vs local inference. Next module 0.2 after reassessment. No other module passed yet.

## Public repository boundary
This roadmap is a learning contract, not a resume or evidence of employer implementations. Keep private company-specific career facts in private conversation context or an explicitly authorized private destination. No changes to application code or production deployments are required by this document.
