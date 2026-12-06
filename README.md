# Aevum: AI Clash-Free Timetable Generator

**AI-powered timetable generation for faculty, classrooms and labs**
Centre for Artificial Intelligence | Session: Jan-June 2026

> By **Shaik Naseer**

---

## Overview

Aevum is a web application that automatically generates optimized, conflict-free class timetables for educational institutions. It models scheduling as a **Constraint Satisfaction Problem (CSP)** and solves it with **greedy construction followed by hill-climbing optimization**.

### Key Features
- **Automated generation:** a full timetable in about 5 seconds
- **Clash prevention:** faculty, room and class overlaps are treated as hard constraints
- **Constraint-aware:** hard and soft constraints, faculty preferred slots, synchronised common subjects
- **Lab handling:** lab subjects are placed in lab rooms
- **Conflict analysis:** every violation is detected and explained
- **Configurable:** days, periods, short breaks and lunch can be changed in Settings
- **Manual editing:** add, edit or delete entries; scores and conflicts update instantly
- **Export:** CSV, JSON and print-ready output
- **Sample data:** pre-loaded 6th-semester data from the Centre for AI

---

## How to Run

### Prerequisites
- Python 3.10 or newer

### Steps

```bash
# 1. Clone the repository
git clone https://github.com/<your-username>/aevum-ai-timetable-generator.git
cd aevum-ai-timetable-generator

# 2. (Optional) create a virtual environment
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Start the server
python run.py
```

Then open **https://aevum-ai-timetable-generator.up.railway.app** in your browser. The database is created and seeded automatically on first start.

---

## System Architecture

```
+--------------+     +--------------+     +--------------+
|   Frontend   |---->|   Backend    |---->|  AI Engine   |
| (HTML/CSS/JS)|<----|  (FastAPI)   |<----|  (CSP Solver)|
+--------------+     +------+-------+     +--------------+
                            |
                     +------v-------+
                     |   Database   |
                     |   (SQLite)   |
                     +--------------+
```

### Technology Stack
| Component | Technology |
|-----------|-----------|
| Frontend | HTML5, CSS3, JavaScript (single-page app) |
| Backend | Python, FastAPI |
| Database | SQLite with SQLAlchemy ORM |
| Validation | Pydantic |
| AI Engine | CSP solver (pure Python) |
| Server | Uvicorn (ASGI) |

---

## AI Algorithm

### Hard Constraints (must never be violated)
- **C1:** a faculty member cannot be in two rooms at the same time
- **C2:** a room cannot host two classes at the same time
- **C3:** a class cannot have two subjects at the same time
- Rooms are limited to their permitted classes and subjects
- Common subjects are synchronised across classes

### Soft Constraints (quality optimization)
- **S1:** avoid gaps in faculty days
- **S2:** at most 2 continuous lectures
- **S3:** balanced daily workload
- **S4:** labs placed in lab rooms
- Each subject spread across different days

### Phases
1. **Greedy construction:** most-constrained classes are placed first
2. **Hill-climbing optimization:** slots are swapped to remove violations and improve the score
3. **Best-attempt selection:** several attempts run and the best valid schedule is kept

**Fitness score** combines a hard-constraint score and a soft-constraint score. Any violation is penalised heavily, which triggers more optimization.

If the input data is over-constrained (for example, too few rooms or faculty), the engine still returns its best result and reports each remaining violation with a reason.

---

## Sample Data (6th Semester)

Seed data comes from the Centre for AI 6th-semester master timetable and includes faculty, subjects, rooms, classes and faculty-subject and class-subject assignments. You can add, edit or delete all of them from the Data Management page.

---

## Project Structure

```
aevum-ai-timetable-generator/
├── run.py                  # Entry point: starts the server
├── requirements.txt        # Python dependencies
├── README.md
├── LICENSE
├── .gitignore
├── backend/
│   ├── __init__.py
│   ├── main.py             # FastAPI server and all API routes
│   ├── models.py           # SQLAlchemy and Pydantic models
│   ├── database.py         # DB setup and seed data
│   ├── config.py           # Days, periods and break settings
│   └── ai_engine.py        # CSP solver
└── static/
    ├── index.html          # Main single-page app
    ├── css/styles.css      # Design system
    └── js/app.js           # Frontend logic
```

`timetable.db` and `config.json` are created automatically on first run.

---

## Pages

1. **Dashboard:** statistics and quick actions
2. **Data Management:** CRUD for faculty, subjects, rooms, classes and assignments
3. **Generate Timetable:** AI generation with parameter control
4. **View Timetable:** interactive grid with class filtering, breaks and lunch
5. **Conflict Analysis:** conflict detection and reporting
6. **Export and Download:** CSV, JSON and print
7. **Settings:** active days, period timings and breaks

---

## Future Enhancements
- Machine-learning-based scheduling prediction
- Mobile app
- Cloud database support
- Drag-and-drop editing
- Multi-semester management

---

## License

Released under the MIT License.
