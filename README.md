# Relief Swarm: Autonomous Emergency Response & Supply Chain Logistics

During floods, roads fail, stock runs low and conditions change by the minute. Relief Swarm is a multi-agent platform that turns a relief request into a safe, costed delivery and **re-plans automatically** when the weather changes.

## The agent swarm

| Agent | Responsibility |
|---|---|
| **Weather agent** | Monitors rainfall per zone; marks zones *warning* (≥50 mm) or *flooded* (≥100 mm) |
| **Supply agent** | Tracks regional supplier inventory; reserves stock atomically |
| **Fleet agent** | Tracks vehicle location, capacity and availability |
| **Route agent** | Dijkstra shortest path that avoids flooded zones (O(E log V)) |
| **Coordinator** | Scores every supplier × vehicle × route combination, dispatches the cheapest safe one, and re-routes or holds active deliveries (critical first) when a zone floods |
| **Briefing (Gemini)** | Optional Google Gemini situation briefing; falls back to rule-based text |

Flow: request → supply candidates → available vehicles → flood-safe route (vehicle → supplier → destination) → reserve + dispatch → weather change → automatic re-plan.

## Run locally
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8080   # open http://localhost:8080
pytest -q                                    # 20 tests
```
Try it: plan 100 water to Riverside, then report 150 mm at Hub A and watch the delivery reroute. Flood Hub B and Hub C as well and it goes on hold.

## Deploy to Cloud Run
```bash
gcloud run deploy relief-swarm --source . --region asia-south1 --allow-unauthenticated
# optional AI briefing:
gcloud run services update relief-swarm --region asia-south1 --set-env-vars GEMINI_API_KEY=YOUR_KEY
```
Use Secret Manager for the key in production; never commit it.

## API
`GET /api/health` · `GET /api/state` · `POST /api/requests` · `POST /api/weather` · `POST /api/dispatches/{id}/complete` · `GET /api/briefing` · interactive docs at `/docs`.

## How it meets the judging criteria
- **Code quality**: one responsibility per agent, typed dataclasses, app factory, docstrings.
- **Security**: strict Pydantic allow-list validation, CSP and security headers, per-IP rate limiting, no inline scripts, `textContent`-only rendering (no XSS), non-root Docker user, secrets from env only, pinned dependencies.
- **Efficiency**: heap-based Dijkstra, in-memory state with a thread lock, bounded event log, polling pauses when the tab is hidden, slim image, no heavy deps.
- **Testing**: 20 pytest tests covering routing, flood avoidance, stock reservation, rerouting/stall/recovery, API validation, headers and rate limiting.
- **Accessibility**: semantic landmarks, skip link, labelled controls, `aria-live` status and agent log, table alternative to the map, 44px targets, visible focus, WCAG AA contrast, reduced-motion support.
- **Problem alignment**: weather monitoring, vehicle tracking, supplier inventory, safe routing around affected areas, autonomous multi-agent order coordination.

## Project layout
```
app/agents.py    agents + coordinator
app/models.py    validated schemas
app/briefing.py  Gemini / rule-based briefing
app/main.py      FastAPI app, security middleware
static/          accessible dashboard (HTML, CSS, JS)
tests/           pytest suite
```
