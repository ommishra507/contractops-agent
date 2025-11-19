# Submission mapping
- Multi-agent system: `backend/app/coordinator.py`, `backend/app/agents/*`
- LLM-powered Coordinator: mocked in `coordinator.py` with `suggestion` template
- Parallel agents: coordinator dispatches policy & memory in parallel
(await_result)
- Loop agents: `agents/loop_agent.py` scans in_review jobs
- Tools: `tools/mcp.py`, `tools/pdf2text.py`, `tools/context_compactor.py`
- Long-running ops: job moves to `in_review`, loop agent polls and supports
resume via checkpoints (db)
- Sessions & Memory: `session_service.py`, `memory_agent.py`
- Context engineering: `context_compactor.py`
- Observability: use `print` logs & job trace ids in messages (extendable to
OpenTelemetry)
- Evaluation: `tests/` contains simple unit tests and an eval path can be added
- A2A Protocol: `a2a_schema.json`
- Deployment: `Dockerfile` + `docker-compose.yml`