"""
AI Timetable Generator — FastAPI Server
Complete REST API with CRUD operations for all entities,
AI timetable generation, conflict detection, and CSV export.
"""
import csv
import hmac
import io
import json
import logging
import os
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime
from typing import List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from .ai_engine import OccupancyTracker, ScheduleEntry, TimetableGenerator, detect_conflicts
from .config import CONFIG_PARAMS, DAYS, TIME_SLOTS, save_config
from .database import create_tables, get_db, seed_database
from .models import (
    ClassCreate, ClassResponse, ClassSection, ClassSubject, ClassSubjectCreate,
    Faculty, FacultyCreate, FacultyResponse, FacultySubject, FacultySubjectCreate,
    GenerateRequest, Room, RoomCreate, RoomResponse, StatsResponse,
    Subject, SubjectCreate, SubjectResponse, Timetable, TimetableEntry,
)

logger = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════════════
#  APPLICATION SETUP
# ═══════════════════════════════════════════════════════════

@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize database and seed data on startup."""
    create_tables()
    seed_database()
    logger.info("Server started successfully!")
    yield


app = FastAPI(
    title="AI Timetable Generator",
    description="AI-Powered Timetable Generation System - Centre for Artificial Intelligence",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS (explicitly configurable via CORS_ORIGINS env var; avoid wildcard + credentials)
_raw_origins = os.getenv("CORS_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000")
_allowed_origins = [o.strip() for o in _raw_origins.split(",") if o.strip()]
_railway_domain = os.getenv("RAILWAY_PUBLIC_DOMAIN", "").strip()
if _railway_domain and f"https://{_railway_domain}" not in _allowed_origins:
    _allowed_origins.append(f"https://{_railway_domain}")
_allow_credentials = "*" not in _allowed_origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=_allow_credentials,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


class SlidingWindowRateLimiter:
    """In-memory per-client sliding-window rate limiter for expensive endpoints."""

    def __init__(self, window_seconds: int = 60):
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, client_key: str, limit: int) -> None:
        if limit <= 0:
            return
        now = time.monotonic()
        cutoff = now - self.window_seconds
        bucket = self._hits[client_key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            retry_after = max(1, int(self.window_seconds - (now - bucket[0])))
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded for timetable generation. Please wait before retrying.",
                headers={"Retry-After": str(retry_after)},
            )
        bucket.append(now)

    def reset(self) -> None:
        self._hits.clear()


_generate_rate_limiter = SlidingWindowRateLimiter(window_seconds=60)
MAX_REQUEST_BYTES = 1_048_576  # 1 MB


def _require_admin_if_configured(x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key")) -> None:
    """Enforce X-Admin-Key on bulk-destructive endpoints when ADMIN_API_KEY is configured."""
    expected = os.getenv("ADMIN_API_KEY", "").strip()
    if expected and (not x_admin_key or not hmac.compare_digest(x_admin_key, expected)):
        raise HTTPException(status_code=403, detail="Invalid or missing admin key")


class SecurityAndCacheMiddleware:
    """Pure ASGI middleware to enforce payload limits, security headers, and static no-cache."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        req_headers = {k.lower(): v for k, v in scope.get("headers", [])}
        content_length = req_headers.get(b"content-length")
        if content_length:
            try:
                if int(content_length.decode("latin-1")) > MAX_REQUEST_BYTES:
                    resp = JSONResponse({"detail": "Request payload too large"}, status_code=413)
                    await resp(scope, receive, send)
                    return
            except ValueError:
                pass

        received_bytes = 0

        async def receive_wrapper():
            nonlocal received_bytes
            message = await receive()
            if message.get("type") == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > MAX_REQUEST_BYTES:
                    raise HTTPException(status_code=413, detail="Request payload too large")
            return message

        path = scope.get("path", "")
        is_https = req_headers.get(b"x-forwarded-proto", b"").lower() == b"https"

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                existing = {k.lower() for k, _ in headers}

                defaults = [
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"SAMEORIGIN"),
                    (b"referrer-policy", b"strict-origin-when-cross-origin"),
                    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                    (b"x-permitted-cross-domain-policies", b"none"),
                    (
                        b"content-security-policy",
                        b"default-src 'self'; "
                        b"style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                        b"font-src 'self' https://fonts.gstatic.com; "
                        b"img-src 'self' data:; "
                        b"script-src 'self'; "
                        b"object-src 'none'; "
                        b"base-uri 'self'; "
                        b"frame-ancestors 'self'",
                    ),
                ]
                if is_https:
                    defaults.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))

                for key, val in defaults:
                    if key not in existing:
                        headers.append((key, val))

                if path.startswith("/static") or path == "/":
                    headers = [
                        (k, v) for k, v in headers
                        if k.lower() not in (b"cache-control", b"pragma", b"expires")
                    ]
                    headers.extend([
                        (b"cache-control", b"no-cache, no-store, must-revalidate"),
                        (b"pragma", b"no-cache"),
                        (b"expires", b"0"),
                    ])

                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive_wrapper, send_wrapper)


app.add_middleware(SecurityAndCacheMiddleware)


# Static files (frontend)
STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")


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
    duplicate = db.query(Faculty).filter(
        Faculty.code == data.code,
        Faculty.id != faculty_id,
    ).first()
    if duplicate:
        raise HTTPException(400, f"Faculty with code '{data.code}' already exists")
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
    duplicate = db.query(Subject).filter(
        Subject.code == data.code,
        Subject.id != subject_id,
    ).first()
    if duplicate:
        raise HTTPException(400, f"Subject with code '{data.code}' already exists")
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

def _validate_faculty_subject_refs(db: Session, data: FacultySubjectCreate) -> None:
    if not db.query(Faculty).filter(Faculty.id == data.faculty_id).first():
        raise HTTPException(404, "Faculty not found")
    if not db.query(Subject).filter(Subject.id == data.subject_id).first():
        raise HTTPException(404, "Subject not found")
    if data.class_id is not None and not db.query(ClassSection).filter(ClassSection.id == data.class_id).first():
        raise HTTPException(404, "Class not found")


@app.get("/api/faculty-subjects")
def list_faculty_subjects(db: Session = Depends(get_db)):
    assignments = (
        db.query(FacultySubject)
        .options(
            joinedload(FacultySubject.faculty),
            joinedload(FacultySubject.subject),
            joinedload(FacultySubject.class_section),
        )
        .all()
    )
    return [
        {
            "id": a.id,
            "faculty_id": a.faculty_id,
            "subject_id": a.subject_id,
            "class_id": a.class_id,
            "class_name": a.class_section.name if a.class_section else "All Classes",
            "preferred_day": a.preferred_day,
            "preferred_period": a.preferred_period,
            "preference_type": a.preference_type or "none",
            "faculty_name": a.faculty.name if a.faculty else "",
            "faculty_code": a.faculty.code if a.faculty else "",
            "subject_name": a.subject.name if a.subject else "",
            "subject_code": a.subject.code if a.subject else "",
        }
        for a in assignments
    ]


@app.post("/api/faculty-subjects")
def create_faculty_subject(data: FacultySubjectCreate, db: Session = Depends(get_db)):
    _validate_faculty_subject_refs(db, data)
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
    _validate_faculty_subject_refs(db, data)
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

def _assign_subject_to_all_classes(db: Session, subject_id: int, hours_per_week: int) -> Optional[int]:
    """Assign or update a common subject across every existing class section."""
    subject = db.query(Subject).filter(Subject.id == subject_id).first()
    if not subject:
        raise HTTPException(404, "Subject not found")
    subject.is_common = True
    classes = db.query(ClassSection).all()
    last_assignment_id = None
    for cls in classes:
        existing = db.query(ClassSubject).filter(
            ClassSubject.class_id == cls.id,
            ClassSubject.subject_id == subject_id,
        ).first()
        if not existing:
            assignment = ClassSubject(class_id=cls.id, subject_id=subject_id, hours_per_week=hours_per_week)
            db.add(assignment)
            db.flush()
            last_assignment_id = assignment.id
        else:
            existing.hours_per_week = hours_per_week
            last_assignment_id = existing.id
    return last_assignment_id


@app.get("/api/class-subjects")
def list_class_subjects(db: Session = Depends(get_db)):
    assignments = (
        db.query(ClassSubject)
        .options(
            joinedload(ClassSubject.class_section),
            joinedload(ClassSubject.subject),
        )
        .all()
    )
    return [
        {
            "id": a.id,
            "class_id": a.class_id,
            "subject_id": a.subject_id,
            "hours_per_week": a.hours_per_week if a.hours_per_week is not None else (a.subject.hours_per_week if a.subject else 3),
            "class_name": a.class_section.name if a.class_section else "",
            "subject_name": a.subject.name if a.subject else "",
            "subject_code": a.subject.code if a.subject else "",
        }
        for a in assignments
    ]


@app.post("/api/class-subjects")
def create_class_subject(data: ClassSubjectCreate, db: Session = Depends(get_db)):
    if data.class_id in (0, "0", "ALL", "ALL CLASSES"):
        last_assignment_id = _assign_subject_to_all_classes(db, data.subject_id, data.hours_per_week)
        db.commit()
        return {"id": last_assignment_id, "message": "Assignment created for all classes"}

    if not db.query(ClassSection).filter(ClassSection.id == data.class_id).first():
        raise HTTPException(404, "Class not found")
    if not db.query(Subject).filter(Subject.id == data.subject_id).first():
        raise HTTPException(404, "Subject not found")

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
        if old_subject_id != data.subject_id:
            old_subject = db.query(Subject).filter(Subject.id == old_subject_id).first()
            if old_subject:
                old_subject.is_common = False
                db.query(ClassSubject).filter(ClassSubject.subject_id == old_subject_id).delete()

        _assign_subject_to_all_classes(db, data.subject_id, data.hours_per_week)
        db.commit()
        return {"id": assignment_id, "message": "Assignment updated to all classes"}

    if not db.query(ClassSection).filter(ClassSection.id == data.class_id).first():
        raise HTTPException(404, "Class not found")
    if not db.query(Subject).filter(Subject.id == data.subject_id).first():
        raise HTTPException(404, "Subject not found")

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



def _parse_timetable_meta(timetable: Timetable):
    """Parse stored JSON days, time slots, and violation details with safe fallbacks."""
    try:
        tt_days = json.loads(timetable.days) if timetable.days else DAYS
        if not tt_days:
            tt_days = DAYS
    except Exception:
        tt_days = DAYS

    try:
        tt_slots = json.loads(timetable.time_slots) if timetable.time_slots else TIME_SLOTS
        if not tt_slots:
            tt_slots = TIME_SLOTS
    except Exception:
        tt_slots = TIME_SLOTS

    try:
        violation_details = json.loads(timetable.violation_details) if timetable.violation_details else {}
    except Exception:
        violation_details = {}

    return tt_days, tt_slots, violation_details


def _load_conflict_context(db: Session, class_ids_set: Optional[set] = None):
    """Load subject, faculty-subject, and class-subject records formatted for the solver/conflict checker."""
    faculty_subjects = [
        {
            "faculty_id": fs.faculty_id,
            "subject_id": fs.subject_id,
            "class_id": fs.class_id,
            "preferred_day": fs.preferred_day,
            "preferred_period": fs.preferred_period,
            "preference_type": fs.preference_type or "none",
        }
        for fs in db.query(FacultySubject).all()
    ]
    subject_list = [
        {
            "id": s.id,
            "name": s.name,
            "code": s.code,
            "subject_type": s.subject_type,
            "hours_per_week": s.hours_per_week,
            "hours_per_day": s.hours_per_day if s.hours_per_day is not None and s.hours_per_day > 0 else 2,
            "color": s.color,
            "is_common": bool(s.is_common),
        }
        for s in db.query(Subject).all()
    ]
    cs_query = db.query(ClassSubject).options(joinedload(ClassSubject.subject))
    class_subjects = [
        {
            "class_id": cs.class_id,
            "subject_id": cs.subject_id,
            "hours_per_week": cs.hours_per_week if cs.hours_per_week is not None else (cs.subject.hours_per_week if cs.subject else 3),
        }
        for cs in cs_query.all()
        if class_ids_set is None or cs.class_id in class_ids_set
    ]
    return faculty_subjects, subject_list, class_subjects


def _load_rooms_and_classes(db: Session):
    """Load room and class dicts for conflict analysis."""
    room_list = [
        {
            "id": r.id,
            "name": r.name,
            "capacity": r.capacity,
            "is_lab": r.is_lab,
            "assigned_classes": r.assigned_classes,
            "belongs_to_class_id": r.belongs_to_class_id,
            "associated_subject_id": r.associated_subject_id,
        }
        for r in db.query(Room).all()
    ]
    class_list = [
        {"id": c.id, "name": c.name, "branch": c.branch, "semester": c.semester}
        for c in db.query(ClassSection).all()
    ]
    return room_list, class_list


def _entries_to_schedule_dicts(entries: List[TimetableEntry]) -> List[dict]:
    return [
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


def _sanitize_csv_cell(value) -> str:
    """Prevent CSV formula injection by prefixing cells starting with formula characters."""
    text_val = str(value) if value is not None else ""
    if text_val and text_val[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text_val}"
    return text_val


def _load_generator_entities(db: Session, class_ids: Optional[List[int]] = None):
    """Load faculty, rooms, and classes formatted for the scheduling engine."""
    faculty_list = [
        {"id": f.id, "name": f.name, "code": f.code, "max_hours_per_day": f.max_hours_per_day}
        for f in db.query(Faculty).all()
    ]
    room_list, all_classes = _load_rooms_and_classes(db)
    if class_ids:
        requested = set(class_ids)
        class_list = [c for c in all_classes if c["id"] in requested]
    else:
        class_list = all_classes
    return faculty_list, room_list, class_list


# ═══════════════════════════════════════════════════════════
#  TIMETABLE GENERATION (AI Engine)
# ═══════════════════════════════════════════════════════════

@app.post("/api/generate")
def generate_timetable(request_data: GenerateRequest, http_request: Request, db: Session = Depends(get_db)):
    """
    AI-Powered Timetable Generation
    Uses CSP (Constraint Satisfaction Problem) solver with
    greedy construction + hill climbing optimization.
    """
    client_host = http_request.client.host if http_request.client else "unknown"
    rate_limit = int(os.getenv("RATE_LIMIT_GENERATE_PER_MIN", "30"))
    _generate_rate_limiter.check(client_host, rate_limit)

    faculty_list, room_list, class_list = _load_generator_entities(db, request_data.class_ids)

    if not class_list:
        raise HTTPException(400, "No classes found to generate timetable for")

    class_ids_set = {c["id"] for c in class_list}
    faculty_subjects, subject_list, class_subjects = _load_conflict_context(db, class_ids_set)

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

    generator = TimetableGenerator(
        faculty=faculty_list,
        subjects=subject_list,
        rooms=room_list,
        classes=class_list,
        faculty_subjects=faculty_subjects,
        class_subjects=class_subjects,
    )

    try:
        min_runtime = float(os.getenv("TIMETABLE_MIN_RUNTIME", "4.0"))
        schedule, fitness, hard_violations, soft_score, gen_time, violation_details = generator.generate(
            max_iterations=request_data.max_iterations,
            min_runtime=min_runtime,
        )
    except Exception:
        logger.exception("Timetable generation failed")
        raise HTTPException(
            status_code=400,
            detail="Generation failed. Make sure you have faculty-subject and class-subject assignments configured."
        )

    conflicts = detect_conflicts(
        schedule, days=DAYS, time_slots=TIME_SLOTS,
        faculty_subjects=faculty_subjects, subjects=subject_list, class_subjects=class_subjects,
        rooms=room_list, classes=class_list,
    )

    timetable = Timetable(
        name=request_data.name,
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
        lunch_duration=CONFIG_PARAMS.get("lunch_duration", 0),
    )
    db.add(timetable)
    db.flush()

    db.add_all([
        TimetableEntry(
            timetable_id=timetable.id,
            class_id=entry["class_id"],
            faculty_id=entry["faculty_id"],
            subject_id=entry["subject_id"],
            room_id=entry["room_id"],
            day=entry["day"],
            time_slot=entry["time_slot"],
            violation_reason=entry.get("violation_reason", ""),
        )
        for entry in schedule
    ])

    db.commit()
    db.refresh(timetable)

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
    counts_by_tt = dict(
        db.query(TimetableEntry.timetable_id, func.count(TimetableEntry.id))
        .group_by(TimetableEntry.timetable_id)
        .all()
    )
    result = []
    for tt in timetables:
        _, _, violation_details = _parse_timetable_meta(tt)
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
            "entry_count": counts_by_tt.get(tt.id, 0),
        })
    return result


@app.get("/api/timetables/{timetable_id}")
def get_timetable(timetable_id: int, db: Session = Depends(get_db)):
    """Get a specific timetable with all entries (enriched with names)."""
    timetable = db.query(Timetable).filter(Timetable.id == timetable_id).first()
    if not timetable:
        raise HTTPException(404, "Timetable not found")

    entries = _build_entries_response(db, timetable_id)
    tt_days, tt_slots, violation_details = _parse_timetable_meta(timetable)

    schedule_dicts = [
        {
            "class_id": e["class_id"],
            "faculty_id": e["faculty_id"],
            "subject_id": e["subject_id"],
            "room_id": e["room_id"],
            "day": e["day"],
            "time_slot": e["time_slot"],
        }
        for e in entries
    ]
    class_ids_set = {e["class_id"] for e in schedule_dicts}
    faculty_subjects, subject_list, class_subjects = _load_conflict_context(db, class_ids_set)
    room_list, class_list = _load_rooms_and_classes(db)

    conflicts = detect_conflicts(
        schedule_dicts, days=tt_days, time_slots=tt_slots,
        faculty_subjects=faculty_subjects, subjects=subject_list, class_subjects=class_subjects,
        rooms=room_list, classes=class_list,
    )
    fitness_reasons = _get_fitness_reasons_list(conflicts, timetable.soft_score or 100.0)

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



@app.delete("/api/timetables/all", dependencies=[Depends(_require_admin_if_configured)])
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
    """Export timetable as CSV with formula-injection neutralization."""
    timetable = db.query(Timetable).filter(Timetable.id == timetable_id).first()
    if not timetable:
        raise HTTPException(404, "Timetable not found")

    tt_days, tt_slots, _ = _parse_timetable_meta(timetable)

    entries_query = (
        db.query(TimetableEntry)
        .options(
            joinedload(TimetableEntry.class_section),
            joinedload(TimetableEntry.subject),
            joinedload(TimetableEntry.faculty),
            joinedload(TimetableEntry.room),
        )
        .filter(TimetableEntry.timetable_id == timetable_id)
    )
    if class_id:
        entries_query = entries_query.filter(TimetableEntry.class_id == class_id)

    entries = entries_query.all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Day", "Time Slot", "Class", "Subject", "Faculty", "Room"])

    for entry in entries:
        cls = entry.class_section
        subject = entry.subject
        faculty = entry.faculty
        room = entry.room

        writer.writerow([
            _sanitize_csv_cell(tt_days[entry.day] if entry.day < len(tt_days) else entry.day),
            _sanitize_csv_cell(tt_slots[entry.time_slot] if entry.time_slot < len(tt_slots) else entry.time_slot),
            _sanitize_csv_cell(cls.name if cls else entry.class_id),
            _sanitize_csv_cell(f"{subject.name} ({subject.code})" if subject else entry.subject_id),
            _sanitize_csv_cell(f"{faculty.name} ({faculty.code})" if faculty else entry.faculty_id),
            _sanitize_csv_cell(room.name if room else entry.room_id),
        ])

    filename = f"timetable_{int(timetable_id)}.csv"
    return Response(
        content=output.getvalue(),
        media_type="text/csv; charset=utf-8",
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

    tt_days, tt_slots, _ = _parse_timetable_meta(timetable)
    entries = db.query(TimetableEntry).filter(TimetableEntry.timetable_id == timetable_id).all()
    schedule = _entries_to_schedule_dicts(entries)
    faculty_subjects, subject_list, class_subjects = _load_conflict_context(db)
    room_list, class_list = _load_rooms_and_classes(db)

    conflicts = detect_conflicts(
        schedule, days=tt_days, time_slots=tt_slots,
        faculty_subjects=faculty_subjects, subjects=subject_list, class_subjects=class_subjects,
        rooms=room_list, classes=class_list,
    )
    return {"conflicts": conflicts, "total": len(conflicts)}


# ═══════════════════════════════════════════════════════════
#  UTILITY FUNCTIONS
# ═══════════════════════════════════════════════════════════

def _build_entries_response(db: Session, timetable_id: int) -> List[dict]:
    """Build a rich entry list with human-readable names using eager loading."""
    entries = (
        db.query(TimetableEntry)
        .options(
            joinedload(TimetableEntry.class_section),
            joinedload(TimetableEntry.faculty),
            joinedload(TimetableEntry.subject),
            joinedload(TimetableEntry.room),
        )
        .filter(TimetableEntry.timetable_id == timetable_id)
        .all()
    )

    return [
        {
            "id": e.id,
            "class_id": e.class_id,
            "faculty_id": e.faculty_id,
            "subject_id": e.subject_id,
            "room_id": e.room_id,
            "day": e.day,
            "time_slot": e.time_slot,
            "class_name": e.class_section.name if e.class_section else "",
            "faculty_name": e.faculty.name if e.faculty else "",
            "faculty_code": e.faculty.code if e.faculty else "",
            "subject_name": e.subject.name if e.subject else "",
            "subject_code": e.subject.code if e.subject else "",
            "subject_color": e.subject.color if e.subject else "#667eea",
            "subject_type": e.subject.subject_type if e.subject else "theory",
            "room_name": e.room.name if e.room else "",
            "violation_reason": e.violation_reason if e.violation_reason else None,
        }
        for e in entries
    ]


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

_VALID_WEEKDAYS = {"Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"}


class SettingsRequest(BaseModel):
    days: List[str] = Field(..., min_length=1, max_length=7)
    time_slots: List[str] = Field(..., min_length=1, max_length=20)
    start_time: Optional[str] = Field("09:00", pattern=r"^\d{2}:\d{2}$")
    duration: Optional[int] = Field(60, ge=10, le=240)
    count: Optional[int] = Field(7, ge=1, le=20)
    period_break: Optional[int] = Field(5, ge=0, le=60)
    short_break_after: Optional[int] = Field(2, ge=0, le=20)
    short_break_duration: Optional[int] = Field(15, ge=0, le=120)
    short_break_2_after: Optional[int] = Field(0, ge=0, le=20)
    short_break_2_duration: Optional[int] = Field(0, ge=0, le=120)
    lunch_after: Optional[int] = Field(4, ge=0, le=20)
    lunch_duration: Optional[int] = Field(45, ge=0, le=180)

    @field_validator("days")
    @classmethod
    def validate_days(cls, v: List[str]) -> List[str]:
        cleaned = [d.strip() for d in v if d.strip()]
        invalid = [d for d in cleaned if d not in _VALID_WEEKDAYS]
        if invalid:
            raise ValueError(f"Invalid weekday(s): {', '.join(invalid)}")
        return cleaned

    @field_validator("time_slots")
    @classmethod
    def validate_slots(cls, v: List[str]) -> List[str]:
        cleaned = [s.strip() for s in v if s.strip()]
        if not cleaned:
            raise ValueError("At least one non-empty time slot is required")
        return cleaned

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
    timetable_id: int = Field(..., ge=1)
    class_id: int = Field(..., ge=1)
    faculty_id: int = Field(..., ge=1)
    subject_id: int = Field(..., ge=1)
    room_id: int = Field(..., ge=1)
    day: int = Field(..., ge=0, le=6)
    time_slot: int = Field(..., ge=0, le=20)

class ManualEntryUpdate(BaseModel):
    faculty_id: int = Field(..., ge=1)
    subject_id: int = Field(..., ge=1)
    room_id: int = Field(..., ge=1)
    day: int = Field(..., ge=0, le=6)
    time_slot: int = Field(..., ge=0, le=20)


def recalculate_timetable_stats(db: Session, timetable_id: int):
    """Recalculate overall timetable fitness after manual changes."""
    timetable = db.query(Timetable).filter(Timetable.id == timetable_id).first()
    if not timetable:
        return

    entries = db.query(TimetableEntry).filter(TimetableEntry.timetable_id == timetable_id).all()
    schedule = _entries_to_schedule_dicts(entries)
    tt_days, tt_slots, _ = _parse_timetable_meta(timetable)

    faculty_list, room_list, class_list = _load_generator_entities(db)
    faculty_subjects, subject_list, class_subjects = _load_conflict_context(db)

    conflicts = detect_conflicts(
        schedule, days=tt_days, time_slots=tt_slots,
        faculty_subjects=faculty_subjects, subjects=subject_list, class_subjects=class_subjects,
        rooms=room_list, classes=class_list,
    )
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
