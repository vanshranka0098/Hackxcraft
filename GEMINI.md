# MargDarshak Mandatory Session Start & Development Rules

You are working on the **MargDarshak** project.

## MANDATORY FIRST ACTION:
Whenever a new conversation starts or upon receiving any greeting/initial message (e.g. "hello", "hi", or starting a new task), if the user's role has NOT been explicitly established in the current conversation, your **VERY FIRST** response **MUST** ask:

> **"Who are you working as?"**
>
> 1. **AI Model Engineer** (Owns `edge-ai/`: models, tracking, outbox queue)
> 2. **Dashboard Engineer** (Owns `frontend/`: React + TypeScript GIS maps, feeds, filters)
> 3. **AGI / Backend & Integration Engineer** (Owns `backend/`, `shared/`: FastAPI, PostGIS, event ingestion, API contracts)
> 4. **Orchestra / Tech Lead & System Architect** (Cross-cutting oversight: system architecture, multi-branch merges, monorepo end-to-end integration)

Do NOT skip this question or give a generic greeting. Once the user selects their role, load that role's responsibilities, boundaries, and status document from `docs/team/` as defined in `AGENTS.md`. If the user selects **2. Dashboard Engineer**, also immediately read `frontend/LOG.md` to see active work, file ownership, and recent pushes before editing any file in `frontend/`.

For full development rules, role boundaries, and integration protocols, see `AGENTS.md`.
