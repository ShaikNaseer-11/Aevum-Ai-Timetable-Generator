# Aevum: AI Clash-Free Timetable Generator

**AI-powered timetable generation for faculty, classrooms, and labs**  
Centre for Artificial Intelligence | Session: Jan–June 2026

> By **Shaik Naseer**, Toshif Ali, and Aditya Yadav

**Live Deployment:** https://aevum-ai-timetable-generator.up.railway.app

---

## Overview

Aevum is a full-stack web application that automatically generates optimized, conflict-free academic timetables. It models institutional scheduling as a **Constraint Satisfaction Problem (CSP)** solved with **greedy construction, hill-climbing optimization, and smoothing** while enforcing hard constraints, room/lab restrictions, faculty slot preferences, and synchronized common subjects.

### Key Features
- **Automated CSP Scheduling:** Generates conflict-free weekly schedules across multiple classes and sections.
- **Hard & Soft Constraints:** Prevents faculty, room, and class overlaps while optimizing workload balance, consecutive lecture caps, and lab-room matching.
- **Room & Lab Constraints:** Enforces lab-only room allocation, break/lunch session boundaries, class-specific room restrictions, and synchronized common subjects.
- **Conflict Analysis & Scoring:** Inspects schedules for overlaps, daily limits, room mismatches, and preference violations with detailed fitness breakdowns.
- **Manual Editing:** Add, edit, or delete individual timetable entries with instant fitness and conflict recalculation.
- **Dynamic Configuration:** Configure active weekdays, period counts, durations, short breaks, and lunch breaks from the Settings page.
- **Export & Print:** Export schedules to formula-injection-safe CSV, JSON, or print-ready layouts.
- **Accessible UI:** Keyboard-navigable sidebar, skip link, ARIA landmarks and dialog focus trapping, `aria-live` status updates, `:focus-visible` indicators, and `prefers-reduced-motion` support.
- **Security Hardening:** Strict `script-src 'self'` Content-Security-Policy (no inline scripts/handlers), configurable CORS, sliding-window rate limiting (`429`), 1 MB payload cap (`413`), optional `ADMIN_API_KEY` protection for bulk deletion, strict Pydantic validation, security response headers (`CSP`, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, `X-Permitted-Cross-Domain-Policies`, HSTS on HTTPS), and XSS-safe frontend rendering.
- **Performance & Efficiency:** Eager-loaded SQLAlchemy queries (`joinedload`), indexed foreign keys, and O(1) solver lookup maps in `TimetableGenerator` and `OccupancyTracker`.
- **Automated Testing:** 14 unit and in-process integration tests covering the CSP engine, API validation, security middleware, and accessibility markup.

---

## Live Application

- **Production URL:** https://aevum-ai-timetable-generator.up.railway.app
- **Health Check Endpoint:** `GET /api/stats`

---

## How to Run Locally

### Prerequisites
- Python 3.11 (see `.python-version`; compatible with Python 3.10+)

### Setup & Start

```bash
# 1. Clone the repository
git clone https://github.com/<your-username>/aevum-ai-timetable-generator.git
cd aevum-ai-timetable-generator

# 2. Create and activate a virtual environment
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Start the server
python run.py
```

Open **http://localhost:8000** in your browser. The SQLite database (`timetable.db`) and `config.json` are initialized and seeded automatically on first startup.

---

## Running Tests

Run the full unit and API integration test suite from the project root:

```bash
python -m unittest discover -s tests -v
```

What the suite covers (14 tests total):
- `tests/test_ai_engine.py` — time parsing, `OccupancyTracker` O(1) lookups and common-subject sharing, conflict-free schedule generation, and conflict detection.
- `tests/test_api.py` — CRUD validation, duplicate-code handling, common-class assignment, timetable generation/editing, CSV formula-injection neutralization, strict CSP/CORS/security headers, rate limiting (`429`), payload limit (`413`), optional `ADMIN_API_KEY` guard (`403`), settings persistence, and accessibility markup checks.

---

## System Architecture

```text
+---------------+      +---------------+      +---------------+
|   Frontend    | ---> |    Backend    | ---> |   AI Engine   |
| (HTML/CSS/JS) | <--- |   (FastAPI)   | <--- |  (CSP Solver) |
+---------------+      +-------+-------+      +---------------+
                               |
                       +-------v-------+
                       |   Database    |
                       |   (SQLite)    |
                       +---------------+
```

### Technology Stack
| Component | Technology |
|-----------|-----------|
| Frontend | HTML5, CSS3, Vanilla JavaScript (SPA) |
| Backend | Python, FastAPI, Pydantic v2 |
| Database | SQLite with SQLAlchemy 2.0 ORM |
| AI Engine | Pure-Python CSP Solver (Greedy + Hill Climbing + Smoothing) |
| Server | Uvicorn (ASGI) |
| Hosting | Railway (`railway.toml` + Railpack) |

---

## AI Scheduling Engine

### Hard Constraints
- **C1:** A faculty member cannot be in two rooms at the same time (except synchronized common subjects).
- **C2:** A room cannot host two classes at the same time (except synchronized common subjects).
- **C3:** A class cannot have two subjects scheduled at the same time.
- Lab/project sessions must be assigned to lab rooms without crossing lunch or short breaks.
- Room-to-class and room-to-subject restrictions are enforced.

### Soft Constraints
- **S1:** Minimize gaps in faculty daily schedules.
- **S2:** Limit continuous lectures to at most 2 hours.
- **S3:** Balance daily workload and subject distribution across the week.
- **S4:** Honor faculty morning, afternoon, and specific period preferences.

### Phases
1. **Greedy Construction:** Schedules constrained labs, common subjects, and preferred slots first.
2. **Hill-Climbing Optimization:** Performs targeted slot swaps and moves to resolve conflicts and improve fitness.
3. **Smoothing & Backfill:** Balances daily subject distribution and populates remaining gaps before final scoring.

---

## Project Structure

```text
AI-Time-Table-main/
├── run.py                  # Application entry point (Uvicorn server)
├── requirements.txt        # Python dependencies
├── railway.toml            # Railway build & deploy configuration
├── config.json             # Dynamic weekdays, period timings, and break settings
├── .python-version         # Pinned Python version
├── .gitignore
├── .railwayignore
├── README.md
├── backend/
│   ├── __init__.py
│   ├── main.py             # FastAPI app, security middleware, and REST API routes
│   ├── models.py           # SQLAlchemy ORM models and Pydantic validation schemas
│   ├── database.py         # SQLite setup, auto-migrations, and 6th-sem seed data
│   ├── config.py           # Configuration loader/saver
│   └── ai_engine.py        # CSP solver, OccupancyTracker, and conflict detector
├── static/
│   ├── index.html          # Accessible single-page application shell
│   ├── css/styles.css      # Design system, focus states, and print styles
│   └── js/app.js           # SPA router, API client, CRUD modals, and timetable grid
└── tests/
    ├── __init__.py
    ├── asgi_client.py      # Zero-dependency in-process ASGI test client
    ├── test_ai_engine.py   # CSP engine and conflict detection unit tests
    └── test_api.py         # End-to-end API, security, and accessibility tests
```

---

## Deployment (Railway)

Configured via `railway.toml` (`RAILPACK` builder, `python run.py` start command, and `/api/stats` health check):

```bash
railway up --detach
```

Optional environment variables:
- `PORT`: Listening port (set automatically by Railway; defaults to `8000`).
- `CORS_ORIGINS`: Comma-separated list of allowed CORS origins (defaults to `http://localhost:8000,http://127.0.0.1:8000` plus `RAILWAY_PUBLIC_DOMAIN` when deployed on Railway).
- `RATE_LIMIT_GENERATE_PER_MIN`: Per-client limit for `POST /api/generate` (defaults to `30`).
- `ADMIN_API_KEY`: Optional secret token required via `X-Admin-Key` header for `DELETE /api/timetables/all` when configured.

---

## Pages

1. **Dashboard:** Live entity counts, quick actions, and recent timetable scores.
2. **Data Management:** Full CRUD for Faculty, Subjects, Rooms, Classes, Faculty–Subject assignments, Class–Subject assignments, and Timings.
3. **Generate Timetable:** Run the CSP optimizer for selected or all classes.
4. **View Timetable:** Interactive weekly grid with class filter, break/lunch rows, and conflict indicators.
5. **Conflict Analysis:** Detailed breakdown of any remaining constraint or preference violations.
6. **Export & Download:** CSV export, JSON download, and print view.
7. **Settings:** Configure active weekdays, auto-generated period slots, short breaks, and lunch duration.

---

## License

Released under the MIT License.
