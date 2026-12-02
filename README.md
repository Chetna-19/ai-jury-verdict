# AI Jury — local functional application

A simplified, unauthenticated development application. **Only run on a trusted local machine with synthetic or non-sensitive data.** All users can see and change all records. Do not expose the ports to a network. AI reports are nonbinding and require legal review.

## Run
Install Docker Engine with Compose v2 (or an appropriate local Docker environment). Allow substantial disk space and RAM for Docling, embedding models and Ollama. 32 GB RAM is a suggested starting point, not a guarantee. CPU inference may take many minutes. Initial downloads require internet access. From this directory:

```sh
cp .env.example .env
# Windows PowerShell: Copy-Item .env.example .env
# Set passwords (URL-safe characters) and optionally LEGAL_SOURCE_HOSTS in .env
 docker compose up -d --build
 docker compose exec ollama ollama pull qwen2.5:3b
```

Open http://localhost:5173; API docs: http://localhost:8000/docs. For a smaller model set OLLAMA_MODEL=qwen2.5:3b in .env, pull it and recreate the API and worker. Review model licenses before use. No paid API required; hardware and electricity costs remain.

## Workflow
1. Use Dashboard to monitor case, evidence and evaluation totals. Create a case from the Create case page; it opens that case's dedicated workspace. In All cases, select a case row to view its details, evidence and evaluation history. Deleting a case asks for confirmation and removes its evidence and evaluations.
2. Upload PDF, DOCX, TXT or images (20 MB limit) using the Evidence section's upload control. Selecting Upload evidence opens Edit case at the upload control; choose a file to stage it, then save. Saving changes updates a case with no evaluation history. If the case has any evaluation history, saving creates a new case with the selected evidence, leaving the original case and its evaluations unchanged. Wait for INDEXED before evaluating; failed extraction can be retried before the case has evaluation history.
3. In Legal knowledge, paste verified legal text, official source URL and effective dates. Approve and index. Use the exact same jurisdiction label as the case. No verified legal corpus is bundled. Import amended versions separately; use nonoverlapping effective dates when possible. The current UI does not edit or retire old versions.
4. Configure jurors using the displayed ID (or a new ID); enable/disable as needed. Five default roles are seeded.
5. Choose an evaluation mode and start:
   - **Fast** uses 3 jurors and collective deliberation (6 LLM calls before retries).
   - **Standard** uses 5 jurors without individual reconsideration (8 calls; default).
   - **Detailed** uses 5 jurors and individual reconsideration (13 calls).

   All modes use `OLLAMA_MODEL` (default `qwen2.5:3b`) unless `OLLAMA_FAST_MODEL` or `OLLAMA_DETAILED_MODEL` is set. Those optional model overrides must already be available in Ollama. Analysis and juror outputs are capped at 768 tokens (the evidence juror at 1024), deliberation at 1024, revised opinions at 512, and Judge AI at 2048; invalid structured output gets one bounded retry. The default Ollama request timeout is 600 seconds. Evaluations are marked failed at the 55-minute soft limit, before Celery's 60-minute hard limit.

   Celery retrieves case evidence and approved date-filtered laws from Qdrant, runs LangGraph analysis, independent jurors, deliberation, Judge AI and citation checks. Select View full evaluation to open the dedicated report page; completed phases appear there as they become available, and the page refreshes progress automatically. This provides earlier partial output but does not reduce total model-processing time. Delete evaluation from the report page to remove it from case history; an already-running evaluation may continue processing, but its result will not be kept.
6. Review report sections and export PDF or JSON. Linking IDs are hidden by default; select Show linking IDs to inspect how findings connect to evidence and laws. REVIEW_REQUIRED means missing legal context or invalid references. Even COMPLETED is not a legally verified verdict.

## Legal source updates
Set LEGAL_SOURCE_HOSTS to a comma-separated list of trusted official HTTPS hostnames in .env, then recreate services. Use Check official sources or wait for the daily Celery Beat schedule. The first successful fetch establishes a raw-content hash baseline; subsequent changes set a persistent change flag. No redirects followed. Changes require manual review and import of a new version. This is change detection, not automatic legal interpretation. Do not allow untrusted hostnames. Neo4j stores law-version/jurisdiction relationships; retrieval uses Qdrant and PostgreSQL, not graph traversal.

## Design
React/TypeScript/Vite -> FastAPI -> PostgreSQL and local files; Celery/Valkey -> Docling/Tesseract -> Sentence Transformers/Qdrant; LangChain Ollama + LangGraph -> structured reports; Neo4j Community for basic legal relationships. Docker Compose persists data in named volumes. API and frontend bind to loopback. No authentication, audit logging, automated tests, Kubernetes, Keycloak, Prometheus, Grafana or CI/CD included. Runtime service diagnostics remain available from Docker if needed.

## Limitations and verification
This is source code for a functional baseline, not a verified production release. Backend tests and the frontend TypeScript production build pass; disposable API flows for evidence viewing, clone/exclusion, and evidence/evaluation deletion were verified. Full model inference and legal accuracy are not verified here. Citation checks validate reference IDs, not whether the law supports a conclusion. Chunk citations are not exact page/section citations. Legal updates are manual after detection. Jobs are persistent but cancellation, crash recovery and robust concurrency control are not implemented. Deleting an evaluation does not stop work already running. PDF uses basic fonts; JSON preserves Unicode. Add authentication and security before any real case data. Use a fresh Compose project/volumes when migrating from the previous project.
