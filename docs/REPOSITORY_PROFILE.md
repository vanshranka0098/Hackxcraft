# MargDarshak — GitHub Repository Profile

## Repository name

`MargDarshak`

The project name is already selected. Keep the same capitalization consistently across the repository, documentation, diagrams and presentation material.

## Short description

Recommended GitHub description:

> Edge-AI-powered urban intelligence platform that turns public transport buses into mobile sensors for road defects, traffic, infrastructure and safety insights through a centralized GIS dashboard.

Shorter alternative (if a compact description is preferred):

> Mobile urban intelligence using bus-mounted cameras, edge AI and centralized GIS analytics.

## Suggested About-section website

Leave the website field empty until the team has a real project website, demo page or documentation site. Do not use a placeholder URL.

## Suggested GitHub topics

```text
edge-ai
computer-vision
smart-city
urban-mobility
gis
geospatial
yolo
opencv
fastapi
postgresql
postgis
mqtt
react
intelligent-transportation
road-monitoring
```

Use only topics that accurately reflect code that exists or the repository's clearly stated project purpose. Remove technologies if the implementation changes.

## Suggested repository tagline

**Turning public transport fleets into mobile urban sensors.**

## Suggested social preview / README banner text

**MargDarshak**  
*Mobile Urban Intelligence Platform*  
Edge AI · Road Intelligence · Traffic Insights · GIS Dashboard

## Recommended repository visibility

- Use **Public** if the team is comfortable sharing source code, documentation and non-sensitive sample data.
- Never commit real camera footage, identifiable passenger imagery, registration-plate evidence, device credentials, private API keys or production location feeds.
- If the project must remain private during development, make it public only after reviewing the repository history and removing sensitive files. Deleting a file in a later commit does not remove it from Git history.

## Initial repository files

```text
README.md
PROJECT_OVERVIEW.md
SYSTEM_ARCHITECTURE.md
API_CONTRACT.md
REPOSITORY_PROFILE.md
.gitignore
LICENSE                 # Add only after choosing a license
.env.example            # Add after config keys are finalized
```

## Suggested GitHub labels

```text
area:edge-ai
area:backend
area:dashboard
area:gis
area:documentation
area:integration
type:bug
type:feature
type:research
type:task
priority:high
priority:medium
priority:low
status:blocked
status:in-progress
status:needs-review
```

## Suggested first milestones

1. **Documentation and contract baseline** — approve project scope, architecture and event schema.
2. **Edge-to-dashboard vertical slice** — sample video to event to database to map marker.
3. **Four-module integration** — connect the specialized AI modules behind the common event builder.
4. **Offline-first synchronization** — SQLite outbox, retry and idempotent ingestion.
5. **Fleet analytics prototype** — spatial grouping, filters and traffic summaries.
6. **Edge hardware validation** — benchmark on selected hardware and document measured performance.

## Suggested first GitHub issue

**Title:** Implement the first end-to-end event pipeline

**Description:**

Build the smallest complete vertical slice of MargDarshak:
- Read a permitted sample video.
- Run one detection module or a deterministic test detector.
- Create an event using `API_CONTRACT.md`.
- Persist it in SQLite.
- Send it to FastAPI.
- Store it in PostgreSQL/PostGIS.
- Display the event on the dashboard map.

**Acceptance criteria:**
- Event payload validates against the agreed schema.
- Retrying the same event does not create a duplicate.
- The event is visible on the dashboard with its event type, timestamp and location.
- Tests cover payload validation and duplicate ingestion.
- Any simulated GPS or test detector is clearly labeled as simulated.

## `.gitignore` baseline

```gitignore
# Secrets and local configuration
.env
.env.*
!.env.example
*.pem
*.key
secrets/

# Python
__pycache__/
*.py[cod]
.pytest_cache/
.mypy_cache/
.ruff_cache/
.venv/
venv/

# Node
node_modules/
dist/
build/
.next/

# Local databases and runtime data
*.db
*.sqlite
*.sqlite3
data/
runtime/
logs/

# Model weights and generated datasets
*.pt
*.pth
*.onnx
*.engine
models/weights/
datasets/
runs/

# Evidence and video
*.mp4
*.mov
*.avi
*.mkv
evidence/
recordings/

# Editors and operating systems
.vscode/
.idea/
.DS_Store
Thumbs.db
```

Review ignore patterns before adopting them. If the team intentionally versions a small approved model or test fixture, use a documented exception or a dedicated artifact registry. Do not commit large weights or sensitive footage by accident.

## License recommendation

Choose a license only after reviewing:
- The team's ownership and institutional requirements.
- Third-party code dependencies.
- Model-weight licenses.
- Dataset terms.
- Map/tile provider terms.
- Any sample evidence or media rights.

An open-source code license does not automatically grant rights to model weights, datasets, maps or footage. Do not claim “MIT licensed” or another license until the actual `LICENSE` file is added and all included assets have been checked.
