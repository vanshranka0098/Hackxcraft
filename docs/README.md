# MargDarshak Documentation

This directory contains architectural specifications, interface definitions, system workflows, and operational guides for **MargDarshak**.

## 1. System Specifications

- [Project Overview & Requirements](PROJECT_OVERVIEW.md) — Problem Statement 26124 context, objectives, functional & non-functional requirements, phases.
- [System Architecture & Component Communication](SYSTEM_ARCHITECTURE.md) — Edge-to-cloud architecture, 4-module pipeline, tracking, outbox pattern, spatial deduplication.
- [API Contract & Event Schema](API_CONTRACT.md) — Schema v1.0.0, event envelope, MQTT/REST transport specifications, and enum registry.
- [GitHub Repository Profile](REPOSITORY_PROFILE.md) — GitHub metadata, topics, label taxonomy, milestones, and initial issues.

## 2. Team Workflow & Role Status (`docs/team/`)

- [AI Model Status & Specs](team/AI_MODEL_STATUS.md) — Owned by **AI Model Engineer** (`edge-ai/`). Model metrics, thresholds, and pipeline status.
- [Dashboard Status & Specs](team/DASHBOARD_STATUS.md) — Owned by **Dashboard Engineer** (`frontend/`). UI components, required endpoints, and mock tracking.
- [AGI / Backend & Integration Status](team/AGI_BACKEND_STATUS.md) — Owned by **AGI / Backend & Integration Engineer** (`backend/`, `shared/`). APIs, DB schemas, and ingestion.
- [Integration Handoff Registry](team/INTEGRATION_HANDOFF.md) — Formal cross-role requests, schema modifications, and feature handoffs.
- [Monorepo Development Log](team/DEVELOPMENT_LOG.md) — Historical record of completed tasks, tests executed, and commit references.
- [Technical Decisions & ADRs](team/TECHNICAL_DECISIONS.md) — Architectural Decision Records governing system design and cross-module contracts.
