"""
AI Timetable Generator — FastAPI Server
Complete REST API with CRUD operations for all entities,
AI timetable generation, conflict detection, and CSV export.
"""
import os
import csv
import io
from datetime import datetime
from typing import List, Optional

from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from .database import create_tables, seed_database, get_db, SessionLocal
from .models import (
    Faculty, Subject, Room, ClassSection, FacultySubject, ClassSubject,
    Timetable, TimetableEntry,
    FacultyCreate, FacultyResponse,
    SubjectCreate, SubjectResponse,
    RoomCreate, RoomResponse,
    ClassCreate, ClassResponse,
    FacultySubjectCreate, FacultySubjectResponse,
    ClassSubjectCreate, ClassSubjectResponse,
    GenerateRequest, TimetableResponse, TimetableEntryResponse,
    StatsResponse,
)
from pydantic import BaseModel
from .config import DAYS, TIME_SLOTS, save_config, CONFIG_PARAMS
from .ai_engine import TimetableGenerator, detect_conflicts

# ═══════════════════════════════════════════════════════════
#  APPLICATION SETUP
# ═══════════════════════════════════════════════════════════

app = FastAPI(
    title="AI Timetable Generator",
    description="AI-Powered Timetable Generation System - Centre for Artificial Intelligence",
    version="1.0.0",
)

# CORS (allow frontend access)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def add_no_cache_headers(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/static") or request.url.path == "/":
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

# Static files (frontend)
STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")


@app.on_event("startup")
def startup():
    """Initialize database and seed data on startup."""
    create_tables()
    seed_database()
    print("  Server started successfully!")


# ═══════════════════════════════════════════════════════════
#  FRONTEND SERVING
# ═══════════════════════════════════════════════════════════

# Mount static files for CSS, JS, assets
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def serve_frontend():
    """Serve the main SPA HTML page."""
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


# ═══════════════════════════════════════════════════════════
#  STATS API
# ═══════════════════════════════════════════════════════════

@app.get("/api/stats", response_model=StatsResponse)
def get_stats(db: Session = Depends(get_db)):
    """Get dashboard statistics."""
    return StatsResponse(
        total_faculty=db.query(Faculty).count(),
        total_subjects=db.query(Subject).count(),
        total_rooms=db.query(Room).count(),
        total_classes=db.query(ClassSection).count(),
        total_timetables=db.query(Timetable).count(),
        total_assignments=db.query(FacultySubject).count() + db.query(ClassSubject).count(),
        lab_rooms=db.query(Room).filter(Room.is_lab == True).count(),
        theory_subjects=db.query(Subject).filter(Subject.subject_type == "theory").count(),
        lab_subjects=db.query(Subject).filter(Subject.subject_type.in_(["lab", "project"])).count(),
    )


# ═══════════════════════════════════════════════════════════
#  FACULTY CRUD
# ═══════════════════════════════════════════════════════════

@app.get("/api/faculty", response_model=List[FacultyResponse])
def list_faculty(db: Session = Depends(get_db)):
    return db.query(Faculty).order_by(Faculty.name).all()


@app.post("/api/faculty", response_model=FacultyResponse)
def create_faculty(data: FacultyCreate, db: Session = Depends(get_db)):
    if db.query(Faculty).filter(Faculty.code == data.code).first():
        raise HTTPException(400, f"Faculty with code '{data.code}' already exists")
    faculty = Faculty(**data.model_dump())
    db.add(faculty)
    db.commit()
    db.refresh(faculty)
    return faculty


@app.put("/api/faculty/{faculty_id}", response_model=FacultyResponse)
def update_faculty(faculty_id: int, data: FacultyCreate, db: Session = Depends(get_db)):
    faculty = db.query(Faculty).filter(Faculty.id == faculty_id).first()
    if not faculty:
        raise HTTPException(404, "Faculty not found")
    for key, value in data.model_dump().items():
        setattr(faculty, key, value)
    db.commit()
    db.refresh(faculty)
    return faculty


@app.delete("/api/faculty/{faculty_id}")
def delete_faculty(faculty_id: int, db: Session = Depends(get_db)):
    faculty = db.query(Faculty).filter(Faculty.id == faculty_id).first()
    if not faculty:
        raise HTTPException(404, "Faculty not found")
    db.delete(faculty)
    db.commit()
    return {"message": "Faculty deleted successfully"}


# ═══════════════════════════════════════════════════════════
#  SUBJECTS CRUD
# ═══════════════════════════════════════════════════════════

@app.get("/api/subjects", response_model=List[SubjectResponse])
def list_subjects(db: Session = Depends(get_db)):
    return db.query(Subject).order_by(Subject.name).all()


@app.post("/api/subjects", response_model=SubjectResponse)
def create_subject(data: SubjectCreate, db: Session = Depends(get_db)):
    if db.query(Subject).filter(Subject.code == data.code).first():
        raise HTTPException(400, f"Subject with code '{data.code}' already exists")
    subject = Subject(**data.model_dump())
    db.add(subject)
    db.commit()
    db.refresh(subject)
    return subject


@app.put("/api/subjects/{subject_id}", response_model=SubjectResponse)
def update_subject(subject_id: int, data: SubjectCreate, db: Session = Depends(get_db)):
    subject = db.query(Subject).filter(Subject.id == subject_id).first()
    if not subject:
        raise HTTPException(404, "Subject not found")
    for key, value in data.model_dump().items():
        setattr(subject, key, value)
    db.commit()
    db.refresh(subject)
    return subject


@app.delete("/api/subjects/{subject_id}")
def delete_subject(subject_id: int, db: Session = Depends(get_db)):
    subject = db.query(Subject).filter(Subject.id == subject_id).first()
    if not subject:
        raise HTTPException(404, "Subject not found")
    db.delete(subject)
    db.commit()
    return {"message": "Subject deleted successfully"}


# ═══════════════════════════════════════════════════════════
#  ROOMS CRUD
# ═══════════════════════════════════════════════════════════

@app.get("/api/rooms", response_model=List[RoomResponse])
def list_rooms(db: Session = Depends(get_db)):
    return db.query(Room).order_by(Room.name).all()


@app.post("/api/rooms", response_model=RoomResponse)
def create_room(data: RoomCreate, db: Session = Depends(get_db)):
    room = Room(**data.model_dump())
    db.add(room)
    db.commit()
    db.refresh(room)
    return room


@app.put("/api/rooms/{room_id}", response_model=RoomResponse)
def update_room(room_id: int, data: RoomCreate, db: Session = Depends(get_db)):
    room = db.query(Room).filter(Room.id == room_id).first()
    if not room:
        raise HTTPException(404, "Room not found")
    for key, value in data.model_dump().items():
        setattr(room, key, value)
    db.commit()
    db.refresh(room)
    return room


@app.delete("/api/rooms/{room_id}")
def delete_room(room_id: int, db: Session = Depends(get_db)):
    room = db.query(Room).filter(Room.id == room_id).first()
    if not room:
        raise HTTPException(404, "Room not found")
    db.delete(room)
    db.commit()
    return {"message": "Room deleted successfully"}


# ═══════════════════════════════════════════════════════════
#  CLASSES CRUD
# ═══════════════════════════════════════════════════════════

@app.get("/api/classes", response_model=List[ClassResponse])
def list_classes(db: Session = Depends(get_db)):
    return db.query(ClassSection).order_by(ClassSection.name).all()


@app.post("/api/classes", response_model=ClassResponse)
def create_class(data: ClassCreate, db: Session = Depends(get_db)):
    cls = ClassSection(**data.model_dump())
    db.add(cls)
    db.commit()
    db.refresh(cls)
    return cls


@app.put("/api/classes/{class_id}", response_model=ClassResponse)
def update_class(class_id: int, data: ClassCreate, db: Session = Depends(get_db)):
    cls = db.query(ClassSection).filter(ClassSection.id == class_id).first()
    if not cls:
        raise HTTPException(404, "Class not found")
    for key, value in data.model_dump().items():
        setattr(cls, key, value)
    db.commit()
    db.refresh(cls)
    return cls


@app.delete("/api/classes/{class_id}")
def delete_class(class_id: int, db: Session = Depends(get_db)):
    cls = db.query(ClassSection).filter(ClassSection.id == class_id).first()
    if not cls:
        raise HTTPException(404, "Class not found")
    db.delete(cls)
    db.commit()
    return {"message": "Class deleted successfully"}


# ═══════════════════════════════════════════════════════════
#  FACULTY-SUBJECT ASSIGNMENTS
# ═══════════════════════════════════════════════════════════

@app.get("/api/faculty-subjects")
def list_faculty_subjects(db: Session = Depends(get_db)):
    assignments = db.query(FacultySubject).all()
    result = []
    for a in assignments:
        faculty = db.query(Faculty).filter(Faculty.id == a.faculty_id).first()
        subject = db.query(Subject).filter(Subject.id == a.subject_id).first()
        cls = db.query(ClassSection).filter(ClassSection.id == a.class_id).first() if a.class_id else None
        result.append({
            "id": a.id,
            "faculty_id": a.faculty_id,
            "subject_id": a.subject_id,
            "class_id": a.class_id,
            "class_name": cls.name if cls else "All Classes",
            "preferred_day": a.preferred_day,
            "preferred_period": a.preferred_period,
            "preference_type": a.preference_type or "none",
            "faculty_name": faculty.name if faculty else "",
            "faculty_code": faculty.code if faculty else "",
            "subject_name": subject.name if subject else "",
            "subject_code": subject.code if subject else "",
        })
    return result


@app.post("/api/faculty-subjects")
def create_faculty_subject(data: FacultySubjectCreate, db: Session = Depends(get_db)):
    # Check for duplicates
    existing = db.query(FacultySubject).filter(
        FacultySubject.faculty_id == data.faculty_id,
        FacultySubject.subject_id == data.subject_id,
        FacultySubject.class_id == data.class_id,
    ).first()
    if existing:
        raise HTTPException(400, "This assignment already exists")
    assignment = FacultySubject(**data.model_dump())
    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    return {"id": assignment.id, "message": "Assignment created"}


@app.put("/api/faculty-subjects/{assignment_id}")
def update_faculty_subject(assignment_id: int, data: FacultySubjectCreate, db: Session = Depends(get_db)):
    assignment = db.query(FacultySubject).filter(FacultySubject.id == assignment_id).first()
    if not assignment:
        raise HTTPException(404, "Assignment not found")
    # Check for duplicate
    existing = db.query(FacultySubject).filter(
        FacultySubject.faculty_id == data.faculty_id,
        FacultySubject.subject_id == data.subject_id,
        FacultySubject.class_id == data.class_id,
        FacultySubject.id != assignment_id,
    ).first()
    if existing:
        raise HTTPException(400, "This assignment already exists")
    for key, value in data.model_dump().items():
        setattr(assignment, key, value)
    db.commit()
    db.refresh(assignment)
    return {"id": assignment.id, "message": "Assignment updated"}


@app.delete("/api/faculty-subjects/{assignment_id}")
def delete_faculty_subject(assignment_id: int, db: Session = Depends(get_db)):
    assignment = db.query(FacultySubject).filter(FacultySubject.id == assignment_id).first()
    if not assignment:
        raise HTTPException(404, "Assignment not found")
    db.delete(assignment)
    db.commit()
    return {"message": "Assignment deleted"}


# ═══════════════════════════════════════════════════════════
#  CLASS-SUBJECT ASSIGNMENTS
# ═══════════════════════════════════════════════════════════

@app.get("/api/class-subjects")
def list_class_subjects(db: Session = Depends(get_db)):
    assignments = db.query(ClassSubject).all()
    result = []
    for a in assignments:
        cls = db.query(ClassSection).filter(ClassSection.id == a.class_id).first()
        subject = db.query(Subject).filter(Subject.id == a.subject_id).first()
        result.append({
            "id": a.id,
            "class_id": a.class_id,
            "subject_id": a.subject_id,
            "hours_per_week": a.hours_per_week if a.hours_per_week is not None else (subject.hours_per_week if subject else 3),
            "class_name": cls.name if cls else "",
            "subject_name": subject.name if subject else "",
            "subject_code": subject.code if subject else "",
        })
    return result


@app.post("/api/class-subjects")
def create_class_subject(data: ClassSubjectCreate, db: Session = Depends(get_db)):
    if data.class_id in (0, "0", "ALL", "ALL CLASSES"):
        # ALL CLASSES
        subject = db.query(Subject).filter(Subject.id == data.subject_id).first()
        if not subject:
            raise HTTPException(404, "Subject not found")
        subject.is_common = True
        classes = db.query(ClassSection).all()
        last_assignment_id = None
        for cls in classes:
            existing = db.query(ClassSubject).filter(
                ClassSubject.class_id == cls.id,
                ClassSubject.subject_id == data.subject_id
            ).first()
            if not existing:
                assignment = ClassSubject(class_id=cls.id, subject_id=data.subject_id, hours_per_week=data.hours_per_week)
                db.add(assignment)
                db.flush()
                last_assignment_id = assignment.id
            else:
                existing.hours_per_week = data.hours_per_week
                last_assignment_id = existing.id
        db.commit()
        return {"id": last_assignment_id, "message": "Assignment created for all classes"}
    else:
        existing = db.query(ClassSubject).filter(
            ClassSubject.class_id == data.class_id,
            ClassSubject.subject_id == data.subject_id,
        ).first()
        if existing:
            raise HTTPException(400, "This assignment already exists")
        assignment = ClassSubject(**data.model_dump())
        db.add(assignment)
        db.commit()
        db.refresh(assignment)
        return {"id": assignment.id, "message": "Assignment created"}


@app.put("/api/class-subjects/{assignment_id}")
def update_class_subject(assignment_id: int, data: ClassSubjectCreate, db: Session = Depends(get_db)):
    assignment = db.query(ClassSubject).filter(ClassSubject.id == assignment_id).first()
    if not assignment:
        raise HTTPException(404, "Assignment not found")
    
    old_subject_id = assignment.subject_id
    
    if data.class_id in (0, "0", "ALL", "ALL CLASSES"):
        # ALL CLASSES
        subject = db.query(Subject).filter(Subject.id == data.subject_id).first()
        if not subject:
            raise HTTPException(404, "Subject not found")
        subject.is_common = True
        
        if old_subject_id != data.subject_id:
            old_subject = db.query(Subject).filter(Subject.id == old_subject_id).first()
            if old_subject:
                old_subject.is_common = False
                db.query(ClassSubject).filter(ClassSubject.subject_id == old_subject_id).delete()
        
        classes = db.query(ClassSection).all()
        for cls in classes:
            existing = db.query(ClassSubject).filter(
                ClassSubject.class_id == cls.id,
                ClassSubject.subject_id == data.subject_id
            ).first()
            if not existing:
                new_assign = ClassSubject(class_id=cls.id, subject_id=data.subject_id, hours_per_week=data.hours_per_week)
                db.add(new_assign)
            else:
                existing.hours_per_week = data.hours_per_week
        
        db.commit()
        return {"id": assignment_id, "message": "Assignment updated to all classes"}
    else:
        old_subject = db.query(Subject).filter(Subject.id == old_subject_id).first()
        if old_subject and old_subject.is_common:
            old_subject.is_common = False
            db.query(ClassSubject).filter(
                ClassSubject.subject_id == old_subject_id,
                ClassSubject.id != assignment_id
            ).delete()
            
        existing = db.query(ClassSubject).filter(
            ClassSubject.class_id == data.class_id,
            ClassSubject.subject_id == data.subject_id,
            ClassSubject.id != assignment_id,
        ).first()
        if existing:
            raise HTTPException(400, "This assignment already exists")
            
        assignment.class_id = data.class_id
        assignment.subject_id = data.subject_id
        assignment.hours_per_week = data.hours_per_week
        db.commit()
        db.refresh(assignment)
        return {"id": assignment.id, "message": "Assignment updated"}


@app.delete("/api/class-subjects/{assignment_id}")
def delete_class_subject(assignment_id: int, db: Session = Depends(get_db)):
    assignment = db.query(ClassSubject).filter(ClassSubject.id == assignment_id).first()
    if not assignment:
        raise HTTPException(404, "Assignment not found")
        
    subject = db.query(Subject).filter(Subject.id == assignment.subject_id).first()
    if subject and subject.is_common:
        subject.is_common = False
        db.query(ClassSubject).filter(ClassSubject.subject_id == assignment.subject_id).delete()
    else:
        db.delete(assignment)
        
    db.commit()
    return {"message": "Assignment deleted"}


def _get_fitness_reasons_list(conflicts: List[dict], soft_score: float) -> List[str]:
    reasons = []
    counts = {}
    for c in conflicts:
        ctype = c.get("type", "")
        if "Room" in ctype:
            key = "Room Mismatch"
        elif "Faculty" in ctype:
            key = "Faculty Overlap"
        elif "Room Double-Booking" in ctype:
            key = "Room Double-Booking"
        elif "Class Overlap" in ctype:
            key = "Class Overlap"
        elif "Limit" in ctype:
            key = "Daily Limit Exceeded"
        elif "Consecutive" in ctype:
            key = "Consecutiveness Violation"
        elif "Preference" in ctype:
            key = "Preference Violation"
        elif "Synchronization" in ctype:
            key = "Synchronization Violation"
        else:
            key = ctype
        counts[key] = counts.get(key, 0) + 1

    for key in sorted(counts.keys()):
        reasons.append(f"{counts[key]}x {key}")

    if soft_score < 95.0:
        reasons.append("Unbalanced Subject Distribution")

    return reasons



# ═══════════════════════════════════════════════════════════
#  TIMETABLE GENERATION (AI Engine)
# ═══════════════════════════════════════════════════════════

@app.post("/api/generate")
def generate_timetable(request: GenerateRequest, db: Session = Depends(get_db)):
    """
    🧠 AI-Powered Timetable Generation
    Uses CSP (Constraint Satisfaction Problem) solver with
    greedy construction + hill climbing optimization.
    """
    # Gather all data
    faculty_list = [
        {"id": f.id, "name": f.name, "code": f.code, "max_hours_per_day": f.max_hours_per_day}
        for f in db.query(Faculty).all()
    ]
    subject_list = [
        {"id": s.id, "name": s.name, "code": s.code, "subject_type": s.subject_type,
         "hours_per_week": s.hours_per_week, "hours_per_day": s.hours_per_day if s.hours_per_day is not None and s.hours_per_day > 0 else 2,
         "color": s.color}
        for s in db.query(Subject).all()
    ]
    room_list = [
        {"id": r.id, "name": r.name, "capacity": r.capacity, "is_lab": r.is_lab,
         "assigned_classes": r.assigned_classes, "belongs_to_class_id": r.belongs_to_class_id, "associated_subject_id": r.associated_subject_id}
        for r in db.query(Room).all()
    ]

    # Filter classes if specific ones requested
    if request.class_ids:
        class_query = db.query(ClassSection).filter(ClassSection.id.in_(request.class_ids))
    else:
        class_query = db.query(ClassSection)

    class_list = [
        {"id": c.id, "name": c.name, "branch": c.branch, "semester": c.semester}
        for c in class_query.all()
    ]

    if not class_list:
        raise HTTPException(400, "No classes found to generate timetable for")

    class_ids_set = {c["id"] for c in class_list}

    faculty_subjects = [
        {
            "faculty_id": fs.faculty_id,
            "subject_id": fs.subject_id,
            "class_id": fs.class_id,
            "preferred_day": fs.preferred_day,
            "preferred_period": fs.preferred_period,
            "preference_type": fs.preference_type or "none"
        }
        for fs in db.query(FacultySubject).all()
    ]
    class_subjects = [
        {"class_id": cs.class_id, "subject_id": cs.subject_id, "hours_per_week": cs.hours_per_week if cs.hours_per_week is not None else (cs.subject.hours_per_week if cs.subject else 3)}
        for cs in db.query(ClassSubject).all()
        if cs.class_id in class_ids_set
    ]

    if not faculty_list:
        raise HTTPException(400, "No faculty configured. Please add faculty in Data Management first.")

    if not subject_list:
        raise HTTPException(400, "No subjects configured. Please add subjects in Data Management first.")

    if not room_list:
        raise HTTPException(400, "No rooms configured. Please add rooms in Data Management first.")

    if not faculty_subjects:
        raise HTTPException(400, "No faculty-subject assignments found. Make sure you have faculty-subject and class-subject assignments configured.")

    if not class_subjects:
        raise HTTPException(400, "No class-subject assignments found. Make sure you have faculty-subject and class-subject assignments configured.")

    # Run AI engine
    generator = TimetableGenerator(
        faculty=faculty_list,
        subjects=subject_list,
        rooms=room_list,
        classes=class_list,
        faculty_subjects=faculty_subjects,
        class_subjects=class_subjects,
    )

    try:
        schedule, fitness, hard_violations, soft_score, gen_time, violation_details = generator.generate(
            max_iterations=request.max_iterations
        )
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(
            status_code=400,
            detail="Generation failed. Make sure you have faculty-subject and class-subject assignments configured."
        )

    # Detect conflicts
    conflicts = detect_conflicts(schedule, days=DAYS, time_slots=TIME_SLOTS, faculty_subjects=faculty_subjects, subjects=subject_list, class_subjects=class_subjects)

    import json
    # Save to database
    timetable = Timetable(
        name=request.name,
        created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        fitness_score=round(fitness, 2),
        hard_violations=hard_violations,
        violation_details=json.dumps(violation_details),
        soft_score=round(soft_score, 2),
        generation_time=round(gen_time, 3),
        status="completed",
        days=json.dumps(DAYS),
        time_slots=json.dumps(TIME_SLOTS),
        short_break_after=CONFIG_PARAMS.get("short_break_after", 0),
        short_break_duration=CONFIG_PARAMS.get("short_break_duration", 0),
        short_break_2_after=CONFIG_PARAMS.get("short_break_2_after", 0),
        short_break_2_duration=CONFIG_PARAMS.get("short_break_2_duration", 0),
        lunch_after=CONFIG_PARAMS.get("lunch_after", 0),
        lunch_duration=CONFIG_PARAMS.get("lunch_duration", 0)
    )
    db.add(timetable)
    db.flush()

    for entry in schedule:
        db_entry = TimetableEntry(
            timetable_id=timetable.id,
            class_id=entry["class_id"],
            faculty_id=entry["faculty_id"],
            subject_id=entry["subject_id"],
            room_id=entry["room_id"],
            day=entry["day"],
            time_slot=entry["time_slot"],
            violation_reason=entry.get("violation_reason", ""),
        )
        db.add(db_entry)

    db.commit()
    db.refresh(timetable)

    # Build rich response with names
    entries_response = _build_entries_response(db, timetable.id)

    return {
        "id": timetable.id,
        "name": timetable.name,
        "created_at": timetable.created_at,
        "fitness_score": timetable.fitness_score,
        "hard_violations": timetable.hard_violations,
        "violation_details": violation_details,
        "soft_score": timetable.soft_score,
        "generation_time": timetable.generation_time,
        "status": timetable.status,
        "days": DAYS,
        "time_slots": TIME_SLOTS,
        "short_break_after": timetable.short_break_after or 0,
        "short_break_duration": timetable.short_break_duration or 0,
        "short_break_2_after": timetable.short_break_2_after or 0,
        "short_break_2_duration": timetable.short_break_2_duration or 0,
        "lunch_after": timetable.lunch_after or 0,
        "lunch_duration": timetable.lunch_duration or 0,
        "entries": entries_response,
        "conflicts": conflicts,
        "total_entries": len(schedule),
        "fitness_reasons": _get_fitness_reasons_list(conflicts, soft_score),
    }



# ═══════════════════════════════════════════════════════════
#  TIMETABLE RETRIEVAL & MANAGEMENT
# ═══════════════════════════════════════════════════════════

@app.get("/api/timetables")
def list_timetables(db: Session = Depends(get_db)):
    """List all generated timetables."""
    timetables = db.query(Timetable).order_by(Timetable.id.desc()).all()
    result = []
    for tt in timetables:
        entry_count = db.query(TimetableEntry).filter(TimetableEntry.timetable_id == tt.id).count()
        try:
            violation_details = json.loads(tt.violation_details) if tt.violation_details else {}
        except Exception:
            violation_details = {}
        result.append({
            "id": tt.id,
            "name": tt.name,
            "created_at": tt.created_at,
            "fitness_score": tt.fitness_score,
            "hard_violations": tt.hard_violations,
            "violation_details": violation_details,
            "soft_score": tt.soft_score,
            "generation_time": tt.generation_time,
            "status": tt.status,
            "entry_count": entry_count,
        })
    return result


@app.get("/api/timetables/{timetable_id}")
def get_timetable(timetable_id: int, db: Session = Depends(get_db)):
    """Get a specific timetable with all entries (enriched with names)."""
    timetable = db.query(Timetable).filter(Timetable.id == timetable_id).first()
    if not timetable:
        raise HTTPException(404, "Timetable not found")

    entries = _build_entries_response(db, timetable_id)

    import json
    try:
        tt_days = json.loads(timetable.days) if timetable.days else DAYS
        tt_slots = json.loads(timetable.time_slots) if timetable.time_slots else TIME_SLOTS
        if not tt_days:
            tt_days = DAYS
        if not tt_slots:
            tt_slots = TIME_SLOTS
    except Exception:
        tt_days = DAYS
        tt_slots = TIME_SLOTS

    # Detect conflicts to generate fitness reasons
    db_entries = db.query(TimetableEntry).filter(TimetableEntry.timetable_id == timetable_id).all()
    schedule_dicts = [
        {
            "class_id": e.class_id,
            "faculty_id": e.faculty_id,
            "subject_id": e.subject_id,
            "room_id": e.room_id,
            "day": e.day,
            "time_slot": e.time_slot,
        }
        for e in db_entries
    ]
    class_ids_set = {e["class_id"] for e in schedule_dicts}
    faculty_subjects = [
        {
            "faculty_id": fs.faculty_id,
            "subject_id": fs.subject_id,
            "class_id": fs.class_id,
            "preferred_day": fs.preferred_day,
            "preferred_period": fs.preferred_period,
            "preference_type": fs.preference_type or "none"
        }
        for fs in db.query(FacultySubject).all()
    ]
    subject_list = [
        {"id": s.id, "name": s.name, "code": s.code, "subject_type": s.subject_type,
         "hours_per_week": s.hours_per_week, "hours_per_day": s.hours_per_day if s.hours_per_day is not None and s.hours_per_day > 0 else 2,
         "color": s.color}
        for s in db.query(Subject).all()
    ]
    class_subjects = [
        {"class_id": cs.class_id, "subject_id": cs.subject_id, "hours_per_week": cs.hours_per_week if cs.hours_per_week is not None else (cs.subject.hours_per_week if cs.subject else 3)}
        for cs in db.query(ClassSubject).all()
        if cs.class_id in class_ids_set
    ]

    conflicts = detect_conflicts(schedule_dicts, days=tt_days, time_slots=tt_slots, faculty_subjects=faculty_subjects, subjects=subject_list, class_subjects=class_subjects)
    fitness_reasons = _get_fitness_reasons_list(conflicts, timetable.soft_score or 100.0)

    try:
        violation_details = json.loads(timetable.violation_details) if timetable.violation_details else {}
    except Exception:
        violation_details = {}

    return {
        "id": timetable.id,
        "name": timetable.name,
        "created_at": timetable.created_at,
        "fitness_score": timetable.fitness_score,
        "hard_violations": timetable.hard_violations,
        "violation_details": violation_details,
        "soft_score": timetable.soft_score,
        "generation_time": timetable.generation_time,
        "status": timetable.status,
        "days": tt_days,
        "time_slots": tt_slots,
        "short_break_after": timetable.short_break_after or 0,
        "short_break_duration": timetable.short_break_duration or 0,
        "short_break_2_after": timetable.short_break_2_after or 0,
        "short_break_2_duration": timetable.short_break_2_duration or 0,
        "lunch_after": timetable.lunch_after or 0,
        "lunch_duration": timetable.lunch_duration or 0,
        "entries": entries,
        "fitness_reasons": fitness_reasons,
    }



@app.delete("/api/timetables/all")
def delete_all_timetables(db: Session = Depends(get_db)):
    db.query(TimetableEntry).delete()
    db.query(Timetable).delete()
    db.commit()
    return {"message": "All saved timetables have been deleted successfully"}


@app.delete("/api/timetables/{timetable_id}")
def delete_timetable(timetable_id: int, db: Session = Depends(get_db)):
    timetable = db.query(Timetable).filter(Timetable.id == timetable_id).first()
    if not timetable:
        raise HTTPException(404, "Timetable not found")
    db.delete(timetable)
    db.commit()
    return {"message": "Timetable deleted successfully"}



# ═══════════════════════════════════════════════════════════
#  EXPORT (CSV)
# ═══════════════════════════════════════════════════════════

@app.get("/api/timetables/{timetable_id}/export/csv")
def export_timetable_csv(timetable_id: int, class_id: Optional[int] = None,
                          db: Session = Depends(get_db)):
    """Export timetable as CSV."""
    timetable = db.query(Timetable).filter(Timetable.id == timetable_id).first()
    if not timetable:
        raise HTTPException(404, "Timetable not found")

    import json
    try:
        tt_days = json.loads(timetable.days) if timetable.days else DAYS
        tt_slots = json.loads(timetable.time_slots) if timetable.time_slots else TIME_SLOTS
        if not tt_days:
            tt_days = DAYS
        if not tt_slots:
            tt_slots = TIME_SLOTS
    except Exception:
        tt_days = DAYS
        tt_slots = TIME_SLOTS

    entries_query = db.query(TimetableEntry).filter(TimetableEntry.timetable_id == timetable_id)
    if class_id:
        entries_query = entries_query.filter(TimetableEntry.class_id == class_id)

    entries = entries_query.all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Day", "Time Slot", "Class", "Subject", "Faculty", "Room"])

    for entry in entries:
        cls = db.query(ClassSection).filter(ClassSection.id == entry.class_id).first()
        subject = db.query(Subject).filter(Subject.id == entry.subject_id).first()
        faculty = db.query(Faculty).filter(Faculty.id == entry.faculty_id).first()
        room = db.query(Room).filter(Room.id == entry.room_id).first()

        writer.writerow([
            tt_days[entry.day] if entry.day < len(tt_days) else entry.day,
            tt_slots[entry.time_slot] if entry.time_slot < len(tt_slots) else entry.time_slot,
            cls.name if cls else entry.class_id,
            f"{subject.name} ({subject.code})" if subject else entry.subject_id,
            f"{faculty.name} ({faculty.code})" if faculty else entry.faculty_id,
            room.name if room else entry.room_id,
        ])

    output.seek(0)
    filename = f"timetable_{timetable_id}.csv"
    return StreamingResponse(
        output,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


# ═══════════════════════════════════════════════════════════
#  CONFLICT DETECTION API
# ═══════════════════════════════════════════════════════════

@app.get("/api/timetables/{timetable_id}/conflicts")
def get_timetable_conflicts(timetable_id: int, db: Session = Depends(get_db)):
    """Analyze a generated timetable for conflicts."""
    timetable = db.query(Timetable).filter(Timetable.id == timetable_id).first()
    if not timetable:
        raise HTTPException(404, "Timetable not found")

    import json
    try:
        tt_days = json.loads(timetable.days) if timetable.days else DAYS
        tt_slots = json.loads(timetable.time_slots) if timetable.time_slots else TIME_SLOTS
        if not tt_days:
            tt_days = DAYS
        if not tt_slots:
            tt_slots = TIME_SLOTS
    except Exception:
        tt_days = DAYS
        tt_slots = TIME_SLOTS

    entries = db.query(TimetableEntry).filter(TimetableEntry.timetable_id == timetable_id).all()
    schedule = [
        {
            "class_id": e.class_id,
            "faculty_id": e.faculty_id,
            "subject_id": e.subject_id,
            "room_id": e.room_id,
            "day": e.day,
            "time_slot": e.time_slot,
        }
        for e in entries
    ]

    faculty_subjects = [
        {
            "faculty_id": fs.faculty_id,
            "subject_id": fs.subject_id,
            "class_id": fs.class_id,
            "preferred_day": fs.preferred_day,
            "preferred_period": fs.preferred_period,
            "preference_type": fs.preference_type or "none"
        }
        for fs in db.query(FacultySubject).all()
    ]
    subject_list = [
        {"id": s.id, "name": s.name, "code": s.code, "subject_type": s.subject_type,
         "hours_per_week": s.hours_per_week, "hours_per_day": s.hours_per_day if s.hours_per_day is not None and s.hours_per_day > 0 else 2,
         "color": s.color}
        for s in db.query(Subject).all()
    ]
    class_subjects = [
        {"class_id": cs.class_id, "subject_id": cs.subject_id, "hours_per_week": cs.hours_per_week if cs.hours_per_week is not None else (cs.subject.hours_per_week if cs.subject else 3)}
        for cs in db.query(ClassSubject).all()
    ]
    conflicts = detect_conflicts(schedule, days=tt_days, time_slots=tt_slots, faculty_subjects=faculty_subjects, subjects=subject_list, class_subjects=class_subjects)
    return {"conflicts": conflicts, "total": len(conflicts)}


# ═══════════════════════════════════════════════════════════
#  UTILITY FUNCTIONS
# ═══════════════════════════════════════════════════════════

def _build_entries_response(db: Session, timetable_id: int) -> List[dict]:
    """Build a rich entry list with human-readable names."""
    entries = db.query(TimetableEntry).filter(
        TimetableEntry.timetable_id == timetable_id
    ).all()

    result = []
    for e in entries:
        cls = db.query(ClassSection).filter(ClassSection.id == e.class_id).first()
        faculty = db.query(Faculty).filter(Faculty.id == e.faculty_id).first()
        subject = db.query(Subject).filter(Subject.id == e.subject_id).first()
        room = db.query(Room).filter(Room.id == e.room_id).first()

        result.append({
            "id": e.id,
            "class_id": e.class_id,
            "faculty_id": e.faculty_id,
            "subject_id": e.subject_id,
            "room_id": e.room_id,
            "day": e.day,
            "time_slot": e.time_slot,
            "class_name": cls.name if cls else "",
            "faculty_name": faculty.name if faculty else "",
            "faculty_code": faculty.code if faculty else "",
            "subject_name": subject.name if subject else "",
            "subject_code": subject.code if subject else "",
            "subject_color": subject.color if subject else "#667eea",
            "subject_type": subject.subject_type if subject else "theory",
            "room_name": room.name if room else "",
            "violation_reason": e.violation_reason if e.violation_reason else None,
        })

    return result


# ═══════════════════════════════════════════════════════════
#  CONSTANTS API (for frontend)
# ═══════════════════════════════════════════════════════════

@app.get("/api/constants")
def get_constants():
    """Return scheduling constants for the frontend."""
    return {
        "days": DAYS,
        "time_slots": TIME_SLOTS,
        "subject_types": ["theory", "lab", "project"],
        "subject_colors": [
            "#667eea", "#06b6d4", "#8b5cf6", "#10b981",
            "#f59e0b", "#ec4899", "#ef4444", "#6b7280",
            "#22d3ee", "#a78bfa", "#34d399", "#fb923c",
        ],
    }


# ═══════════════════════════════════════════════════════════
#  SETTINGS API (Dynamic Period Timings & Active Days)
# ═══════════════════════════════════════════════════════════

class SettingsRequest(BaseModel):
    days: List[str]
    time_slots: List[str]
    start_time: Optional[str] = "09:00"
    duration: Optional[int] = 60
    count: Optional[int] = 7
    period_break: Optional[int] = 5
    short_break_after: Optional[int] = 2
    short_break_duration: Optional[int] = 15
    short_break_2_after: Optional[int] = 0
    short_break_2_duration: Optional[int] = 0
    lunch_after: Optional[int] = 4
    lunch_duration: Optional[int] = 45

@app.get("/api/settings")
def get_settings():
    """Get active days and period timings."""
    return {
        "days": DAYS,
        "time_slots": TIME_SLOTS,
        **CONFIG_PARAMS
    }

@app.post("/api/settings")
def update_settings(data: SettingsRequest):
    """Save active days and period timings."""
    if not data.days:
        raise HTTPException(400, "At least one active day is required")
    if not data.time_slots:
        raise HTTPException(400, "At least one time slot is required")
    
    params = {
        "start_time": data.start_time,
        "duration": data.duration,
        "count": data.count,
        "period_break": data.period_break,
        "short_break_after": data.short_break_after,
        "short_break_duration": data.short_break_duration,
        "short_break_2_after": data.short_break_2_after,
        "short_break_2_duration": data.short_break_2_duration,
        "lunch_after": data.lunch_after,
        "lunch_duration": data.lunch_duration
    }
    
    success = save_config(data.days, data.time_slots, params)
    if not success:
        raise HTTPException(500, "Failed to save settings")
    return {
        "message": "Settings updated successfully",
        "days": DAYS,
        "time_slots": TIME_SLOTS,
        **CONFIG_PARAMS
    }


# ═══════════════════════════════════════════════════════════
#  MANUAL TIMETABLE ENTRY CRUD
# ═══════════════════════════════════════════════════════════

class ManualEntryCreate(BaseModel):
    timetable_id: int
    class_id: int
    faculty_id: int
    subject_id: int
    room_id: int
    day: int
    time_slot: int

class ManualEntryUpdate(BaseModel):
    faculty_id: int
    subject_id: int
    room_id: int
    day: int
    time_slot: int


def recalculate_timetable_stats(db: Session, timetable_id: int):
    """Recalculate overall timetable fitness after manual changes."""
    timetable = db.query(Timetable).filter(Timetable.id == timetable_id).first()
    if not timetable:
        return

    # Gather entries
    entries = db.query(TimetableEntry).filter(TimetableEntry.timetable_id == timetable_id).all()
    schedule = [
        {
            "class_id": e.class_id,
            "faculty_id": e.faculty_id,
            "subject_id": e.subject_id,
            "room_id": e.room_id,
            "day": e.day,
            "time_slot": e.time_slot,
        }
        for e in entries
    ]

    import json
    try:
        tt_days = json.loads(timetable.days) if timetable.days else DAYS
        tt_slots = json.loads(timetable.time_slots) if timetable.time_slots else TIME_SLOTS
        if not tt_days:
            tt_days = DAYS
        if not tt_slots:
            tt_slots = TIME_SLOTS
    except Exception:
        tt_days = DAYS
        tt_slots = TIME_SLOTS

    # Rebuild data lists for scorer
    faculty_list = [{"id": f.id, "name": f.name, "code": f.code, "max_hours_per_day": f.max_hours_per_day} for f in db.query(Faculty).all()]
    subject_list = [{"id": s.id, "name": s.name, "code": s.code, "subject_type": s.subject_type, "hours_per_week": s.hours_per_week, "hours_per_day": s.hours_per_day if s.hours_per_day is not None and s.hours_per_day > 0 else 2, "color": s.color} for s in db.query(Subject).all()]
    room_list = [{"id": r.id, "name": r.name, "capacity": r.capacity, "is_lab": r.is_lab} for r in db.query(Room).all()]
    class_list = [{"id": c.id, "name": c.name, "branch": c.branch, "semester": c.semester} for c in db.query(ClassSection).all()]
    faculty_subjects = [{"faculty_id": fs.faculty_id, "subject_id": fs.subject_id} for fs in db.query(FacultySubject).all()]
    class_subjects = [{"class_id": cs.class_id, "subject_id": cs.subject_id, "hours_per_week": cs.hours_per_week if cs.hours_per_week is not None else (cs.subject.hours_per_week if cs.subject else 3)} for cs in db.query(ClassSubject).all()]

    # Detect conflicts
    conflicts = detect_conflicts(schedule, days=tt_days, time_slots=tt_slots, faculty_subjects=faculty_subjects, subjects=subject_list, class_subjects=class_subjects)
    hard_violations = len(conflicts)

    generator = TimetableGenerator(
        faculty=faculty_list,
        subjects=subject_list,
        rooms=room_list,
        classes=class_list,
        faculty_subjects=faculty_subjects,
        class_subjects=class_subjects,
        days=tt_days,
        time_slots=tt_slots,
    )

    # Initialize tracker and occupy slots
    from .ai_engine import OccupancyTracker, ScheduleEntry
    tracker = OccupancyTracker(time_slots=tt_slots)
    schedule_objs = []
    for e in entries:
        se = ScheduleEntry(e.class_id, e.subject_id, e.faculty_id, e.room_id, e.day, e.time_slot)
        schedule_objs.append(se)
        tracker.occupy(e.faculty_id, e.room_id, e.class_id, e.subject_id, e.day, e.time_slot)

    # Calculate soft and fitness scores
    soft_score = generator._calculate_soft_score(schedule_objs, tracker)
    fitness = generator._calculate_fitness(hard_violations, soft_score)

    # Populate violation reasons
    generator._populate_violation_reasons(schedule_objs)
    for db_e, se in zip(entries, schedule_objs):
        db_e.violation_reason = se.violation_reason

    # Save to db
    timetable.fitness_score = round(fitness, 2)
    timetable.hard_violations = hard_violations
    timetable.soft_score = round(soft_score, 2)
    db.commit()


@app.post("/api/timetable-entries")
def create_timetable_entry(data: ManualEntryCreate, db: Session = Depends(get_db)):
    """Manually add an assignment to the timetable."""
    # Validate entities exist
    if not db.query(Timetable).filter(Timetable.id == data.timetable_id).first():
        raise HTTPException(404, "Timetable not found")
    if not db.query(ClassSection).filter(ClassSection.id == data.class_id).first():
        raise HTTPException(404, "Class section not found")
    if not db.query(Faculty).filter(Faculty.id == data.faculty_id).first():
        raise HTTPException(404, "Faculty member not found")
    if not db.query(Subject).filter(Subject.id == data.subject_id).first():
        raise HTTPException(404, "Subject not found")
    if not db.query(Room).filter(Room.id == data.room_id).first():
        raise HTTPException(404, "Room not found")

    # Create entry
    entry = TimetableEntry(**data.model_dump())
    db.add(entry)
    db.commit()

    # Recalculate parent timetable scores
    recalculate_timetable_stats(db, data.timetable_id)

    return {"message": "Timetable entry created manually", "id": entry.id}


@app.put("/api/timetable-entries/{entry_id}")
def update_timetable_entry(entry_id: int, data: ManualEntryUpdate, db: Session = Depends(get_db)):
    """Manually update an existing timetable assignment."""
    entry = db.query(TimetableEntry).filter(TimetableEntry.id == entry_id).first()
    if not entry:
        raise HTTPException(404, "Timetable entry not found")

    # Validate entities exist
    if not db.query(Faculty).filter(Faculty.id == data.faculty_id).first():
        raise HTTPException(404, "Faculty member not found")
    if not db.query(Subject).filter(Subject.id == data.subject_id).first():
        raise HTTPException(404, "Subject not found")
    if not db.query(Room).filter(Room.id == data.room_id).first():
        raise HTTPException(404, "Room not found")

    # Update entry fields
    for key, val in data.model_dump().items():
        setattr(entry, key, val)
    
    db.commit()

    # Recalculate parent timetable scores
    recalculate_timetable_stats(db, entry.timetable_id)

    return {"message": "Timetable entry updated"}


@app.delete("/api/timetable-entries/{entry_id}")
def delete_timetable_entry(entry_id: int, db: Session = Depends(get_db)):
    """Manually remove a timetable assignment."""
    entry = db.query(TimetableEntry).filter(TimetableEntry.id == entry_id).first()
    if not entry:
        raise HTTPException(404, "Timetable entry not found")

    timetable_id = entry.timetable_id
    db.delete(entry)
    db.commit()

    # Recalculate parent timetable scores
    recalculate_timetable_stats(db, timetable_id)

    return {"message": "Timetable entry deleted"}
