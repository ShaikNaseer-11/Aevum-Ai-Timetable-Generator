"""
AI Timetable Generator — CSP-Based Scheduling Engine
Implements a Constraint Satisfaction Problem (CSP) solver using
Greedy Construction + Hill Climbing Optimization.

Algorithm based on the System Design Framework Report:
- Phase 1: Greedy construction with constraint-aware slot selection
- Phase 2: Hill climbing to optimize soft constraints
- Phase 3: Final fitness evaluation

Hard Constraints (must NEVER violate):
  C1: Faculty cannot be in 2 rooms at the same time
  C2: Room cannot host 2 classes at the same time
  C3: Class cannot have 2 subjects at the same time

Soft Constraints (optimization quality):
  S1: Maximize consecutive free slots for faculty (avoid gaps)
  S2: Limit continuous lectures to max 2 hours
  S3: Balanced daily workload distribution
  S4: Lab sessions assigned to lab rooms
"""
import random
import copy
import time
from typing import List, Dict, Tuple, Optional

# ═══════════════════════════════════════════════════════════
#  CONSTANTS (Dynamic)
# ═══════════════════════════════════════════════════════════

from .config import DAYS, TIME_SLOTS, CONFIG_PARAMS


# ═══════════════════════════════════════════════════════════
#  DATA STRUCTURES
# ═══════════════════════════════════════════════════════════

class ScheduleEntry:
    """A single assignment in the timetable."""
    def __init__(self, class_id: int, subject_id: int, faculty_id: int,
                 room_id: int, day: int, time_slot: int):
        self.class_id = class_id
        self.subject_id = subject_id
        self.faculty_id = faculty_id
        self.room_id = room_id
        self.day = day
        self.time_slot = time_slot
        self.violation_reason = ""

    def to_dict(self) -> dict:
        return {
            "class_id": self.class_id,
            "subject_id": self.subject_id,
            "faculty_id": self.faculty_id,
            "room_id": self.room_id,
            "day": self.day,
            "time_slot": self.time_slot,
            "violation_reason": self.violation_reason,
        }

    def __repr__(self):
        return f"Entry(C{self.class_id}, S{self.subject_id}, F{self.faculty_id}, R{self.room_id}, D{self.day}, T{self.time_slot})"


class ScheduleTask:
    """A task that needs to be scheduled: one lecture hour (or block) of a subject for a class."""
    def __init__(self, class_id: int, subject_id: int, faculty_id: int,
                 is_lab: bool = False, preferred_day: Optional[int] = None, preferred_period: Optional[int] = None,
                 preference_type: Optional[str] = "none", block_size: int = 1, hour_index: int = 0):
        self.class_id = class_id
        self.subject_id = subject_id
        self.faculty_id = faculty_id
        self.is_lab = is_lab
        self.preferred_day = preferred_day
        self.preferred_period = preferred_period
        self.preference_type = preference_type
        self.block_size = block_size
        self.hour_index = hour_index


# ═══════════════════════════════════════════════════════════
#  OCCUPANCY TRACKER
# ═══════════════════════════════════════════════════════════

class OccupancyTracker:
    """Tracks what's occupied to enable O(1) constraint checking."""

    def __init__(self, time_slots: List[str] = None, common_subjects: set = None, room_id_to_name: Dict[int, str] = None):
        self.time_slots = time_slots if time_slots is not None else TIME_SLOTS
        self.common_subjects = common_subjects if common_subjects is not None else set()
        self.room_id_to_name = room_id_to_name if room_id_to_name is not None else {}
        self.faculty_slots = {}   # (faculty_id, day, slot) -> subject_id
        self.room_slots = {}      # (room_name, day, slot) -> subject_id
        self.class_slots = {}     # (class_id, day, slot) -> subject_id
        self.class_day_subjects = {}  # (class_id, day) -> set of subject_ids
        self.class_subject_day_counts = {}  # (class_id, subject_id, day) -> count
        self.class_day_slots = {}    # (class_id, day) -> set of occupied slot indices
        self.faculty_day_slots = {}  # (faculty_id, day) -> set of occupied slot indices

    def is_available(self, faculty_id: int, room_id: int, class_id: int,
                     day: int, slot: int, subject_id: Optional[int] = None) -> bool:
        """Check if all three hard constraints are satisfied."""
        f_sub = self.faculty_slots.get((faculty_id, day, slot))
        if f_sub is not None:
            if subject_id is None or f_sub != subject_id or subject_id not in self.common_subjects:
                return False
                
        room_name = self.room_id_to_name.get(room_id, str(room_id))
        r_sub = self.room_slots.get((room_name, day, slot))
        if r_sub is not None:
            if subject_id is None or r_sub != subject_id or subject_id not in self.common_subjects:
                return False
                
        if self.class_slots.get((class_id, day, slot)) is not None:
            return False
            
        return True

    def occupy(self, faculty_id: int, room_id: int, class_id: int,
               subject_id: int, day: int, slot: int):
        """Mark a slot as occupied."""
        self.faculty_slots[(faculty_id, day, slot)] = subject_id
        room_name = self.room_id_to_name.get(room_id, str(room_id))
        self.room_slots[(room_name, day, slot)] = subject_id
        self.class_slots[(class_id, day, slot)] = subject_id
        key = (class_id, day)
        if key not in self.class_day_subjects:
            self.class_day_subjects[key] = set()
        self.class_day_subjects[key].add(subject_id)

        self.class_day_slots.setdefault((class_id, day), set()).add(slot)
        self.faculty_day_slots.setdefault((faculty_id, day), set()).add(slot)
        
        # Track counts of subject per class per day
        key_count = (class_id, subject_id, day)
        self.class_subject_day_counts[key_count] = self.class_subject_day_counts.get(key_count, 0) + 1

    def release(self, faculty_id: int, room_id: int, class_id: int,
                subject_id: int, day: int, slot: int):
        """Release a slot."""
        self.faculty_slots.pop((faculty_id, day, slot), None)
        room_name = self.room_id_to_name.get(room_id, str(room_id))
        self.room_slots.pop((room_name, day, slot), None)
        self.class_slots.pop((class_id, day, slot), None)
        key = (class_id, day)
        if key in self.class_day_subjects:
            self.class_day_subjects[key].discard(subject_id)

        if (class_id, day) in self.class_day_slots:
            self.class_day_slots[(class_id, day)].discard(slot)
        if (faculty_id, day) in self.faculty_day_slots:
            self.faculty_day_slots[(faculty_id, day)].discard(slot)
            
        # Track counts of subject per class per day
        key_count = (class_id, subject_id, day)
        if key_count in self.class_subject_day_counts:
            self.class_subject_day_counts[key_count] -= 1
            if self.class_subject_day_counts[key_count] <= 0:
                self.class_subject_day_counts.pop(key_count, None)

    def get_class_lectures_on_day(self, class_id: int, day: int) -> int:
        """Count how many lectures a class has on a specific day in O(1)."""
        return len(self.class_day_slots.get((class_id, day), ()))

    def get_faculty_lectures_on_day(self, faculty_id: int, day: int) -> int:
        """Count how many lectures a faculty has on a specific day in O(1)."""
        return len(self.faculty_day_slots.get((faculty_id, day), ()))

    def get_subject_count_on_day(self, class_id: int, subject_id: int, day: int) -> int:
        """Count occurrences of a subject for a class on a given day."""
        key = (class_id, day)
        subjects = self.class_day_subjects.get(key, set())
        return 1 if subject_id in subjects else 0

    def get_class_subject_day_count(self, class_id: int, subject_id: int, day: int) -> int:
        """Count how many times a subject is scheduled for a class on a specific day."""
        return self.class_subject_day_counts.get((class_id, subject_id, day), 0)


def parse_time_to_minutes(time_str: str) -> int:
    """Parse a time string like '10:00', '02:00 PM', or '13:00' to minutes from midnight."""
    time_str = time_str.strip().lower()
    is_pm = "pm" in time_str
    is_am = "am" in time_str
    
    # Remove am/pm indicators
    time_str = time_str.replace("am", "").replace("pm", "").strip()
    
    parts = time_str.split(":")
    if len(parts) != 2:
        return 0
        
    try:
        hour = int(parts[0])
        minute = int(parts[1])
    except ValueError:
        return 0
        
    if is_pm and hour < 12:
        hour += 12
    elif is_am and hour == 12:
        hour = 0
    elif not is_am and not is_pm:
        # Standard institutional range assumption (8 AM to 7 PM)
        if 1 <= hour <= 7:
            hour += 12
            
    return hour * 60 + minute


# ═══════════════════════════════════════════════════════════
#  CSP TIMETABLE GENERATOR
# ═══════════════════════════════════════════════════════════

class TimetableGenerator:
    """
    AI-Powered Timetable Generator using CSP + Hill Climbing.

    Input Data Format:
    - faculty: list of dicts with 'id', 'name', 'code', 'max_hours_per_day'
    - subjects: list of dicts with 'id', 'name', 'code', 'subject_type', 'hours_per_week', 'color'
    - rooms: list of dicts with 'id', 'name', 'capacity', 'is_lab'
    - classes: list of dicts with 'id', 'name', 'branch', 'semester'
    - faculty_subjects: list of dicts with 'faculty_id', 'subject_id'
    - class_subjects: list of dicts with 'class_id', 'subject_id', 'hours_per_week'
    """

    def __init__(self, faculty: List[dict], subjects: List[dict],
                 rooms: List[dict], classes: List[dict],
                 faculty_subjects: List[dict], class_subjects: List[dict],
                 days: List[str] = None, time_slots: List[str] = None):
        self.days = days if days is not None else DAYS
        self.time_slots = time_slots if time_slots is not None else TIME_SLOTS
        self.faculty = {f["id"]: f for f in faculty}
        self.subjects = {s["id"]: s for s in subjects}
        self.rooms = rooms
        self.room_id_to_name = {r["id"]: r["name"] for r in rooms}
        self.classes = {c["id"]: c for c in classes}

        self.faculty_subjects = faculty_subjects

        # Build mapping: subject_id -> list of eligible faculty_ids
        self.subject_faculty_map: Dict[int, List[int]] = {}
        for fs in faculty_subjects:
            sid = fs["subject_id"]
            fid = fs["faculty_id"]
            if sid not in self.subject_faculty_map:
                self.subject_faculty_map[sid] = []
            if fid not in self.subject_faculty_map[sid]:
                self.subject_faculty_map[sid].append(fid)

        # Build mapping: class_id -> list of (subject_id, hours_per_week)
        self.class_subject_map: Dict[int, List[Tuple[int, int]]] = {}
        for cs in class_subjects:
            cid = cs["class_id"]
            sid = cs["subject_id"]
            # Fetch weekly hours directly from the individual Class-Subject assignment row
            hrs = cs.get("hours_per_week") if cs.get("hours_per_week") is not None else 3
            if cid not in self.class_subject_map:
                self.class_subject_map[cid] = []
            self.class_subject_map[cid].append((sid, hrs))

        # Dynamic redistribution of theory subject hours
        self.common_subjects = {sid for sid, s in self.subjects.items() if s.get("is_common")}
        total_slots = len(self.days) * len(self.time_slots)

        for cid in list(self.class_subject_map.keys()):
            # Step 1: Strict High-Priority Allocation
            # - Allocate all LAB subjects strictly by their defined hours
            # - Allocate known theory subjects (NOT equal to 7) by their defined hours
            labs = []
            known_theories = []
            placeholders = []

            for sid, hrs in self.class_subject_map[cid]:
                sub_info = self.subjects.get(sid, {})
                is_lab = sub_info.get("subject_type", "").lower() in ("lab", "project")
                
                if is_lab:
                    labs.append((sid, hrs))
                else:
                    is_placeholder = (
                        sub_info.get("hours_per_week") == 7 and 
                        sub_info.get("hours_per_day") == 7
                    )
                    if is_placeholder:
                        placeholders.append((sid, hrs))
                    else:
                        known_theories.append((sid, hrs))
            
            # Step 2: Calculate Remaining Gaps
            lab_hours_total = sum(hrs for _, hrs in labs)
            known_theory_hours_total = sum(hrs for _, hrs in known_theories)
            step1_hours_total = lab_hours_total + known_theory_hours_total
            
            remaining_slots = max(0, total_slots - step1_hours_total)

            # Step 3: Dynamic Mathematical Equal Split
            allocated_placeholder_hours = {}
            if placeholders:
                # Sort placeholders by ID for deterministic and balanced ordering across all sections
                placeholders.sort(key=lambda x: x[0])
                num_placeholders = len(placeholders)
                base_alloc = remaining_slots // num_placeholders
                remainder = remaining_slots % num_placeholders
                for i, (sid, _) in enumerate(placeholders):
                    allocated_placeholder_hours[sid] = base_alloc + (1 if i < remainder else 0)

            # Update class_subject_map[cid] with the resolved hours
            updated_subjects = []
            for sid, hrs in labs:
                updated_subjects.append((sid, hrs))
            for sid, hrs in known_theories:
                updated_subjects.append((sid, hrs))
            for sid, _ in placeholders:
                updated_subjects.append((sid, allocated_placeholder_hours[sid]))

            self.class_subject_map[cid] = updated_subjects

        # Separate rooms by type
        self.lab_rooms = [r for r in rooms if r.get("is_lab")]
        self.theory_rooms = [r for r in rooms if not r.get("is_lab")]

        # Build preference map: (class_id, subject_id, faculty_id) -> (preference_type, preferred_day, preferred_period)
        self.pref_map = {}
        for fs in faculty_subjects:
            cid = fs.get("class_id")
            sid = fs.get("subject_id")
            fid = fs.get("faculty_id")
            pref_period = fs.get("preferred_period") if fs.get("preferred_period") is not None else fs.get("preferred_slot")
            
            # Robust parsing of string period representation (e.g. 'PERIOD 4' or 'PERIOD 5') to integer index
            if isinstance(pref_period, str):
                pref_period = pref_period.strip().upper()
                if "PERIOD" in pref_period:
                    try:
                        pref_period = int(pref_period.replace("PERIOD", "").strip()) - 1
                    except ValueError:
                        pass
            
            pref_type = fs.get("preference_type") or "none"
            if pref_period is not None and pref_period != "NONE" and pref_period != "":
                if pref_type == "none" or pref_type == "":
                    pref_type = "specific"
            else:
                pref_period = None

            self.pref_map[(cid, sid, fid)] = (
                pref_type,
                fs.get("preferred_day"),
                pref_period
            )
            if cid is None:
                self.pref_map[(None, sid, fid)] = (
                    pref_type,
                    fs.get("preferred_day"),
                    pref_period
                )

        # Determine dynamic afternoon slot threshold (first slot starting at or after 1:00 PM / 13:00)
        self.afternoon_threshold = 3  # Default fallback
        try:
            for i, slot_str in enumerate(self.time_slots):
                start_str = slot_str.split('-')[0].strip()
                start_min = parse_time_to_minutes(start_str)
                if start_min >= 780:  # 13:00 / 1:00 PM
                    self.afternoon_threshold = i
                    break
        except Exception:
            pass

    def generate(self, max_iterations: int = 2000, min_runtime: float = 4.0) -> Tuple[List[dict], float, int, float, float, dict]:
        """
        Generate an optimized timetable.
        Enforces a strict background computation window of 3.5 to 5.0 seconds,
        continuously mutating/optimizing, and discarding runs that breach faculty preferred slots.

        Returns:
            (schedule_entries, fitness_score, hard_violations, soft_score, generation_time)
        """
        self.violations = 0  # Ensure the violation counter resets back to 0 at the absolute start of every timetable generation run
        start_time = time.time()

        best_valid_schedule = None
        best_valid_tracker = None
        best_valid_fitness = -1
        best_valid_soft = 0

        best_any_schedule = None
        best_any_tracker = None
        best_any_fitness = -1
        best_any_hard = 999
        best_any_soft = 0

        # Run attempts to find a valid schedule, optimizing continuously
        attempt = 0
        while True:
            attempt += 1
            schedule, tracker = self._greedy_construction()

            # Hill climbing optimization
            schedule, tracker = self._hill_climbing(
                schedule, tracker,
                iterations=max_iterations // 4
            )

            self._backfill_empty_slots(schedule, tracker)

            # Resolve any daily cap violations immediately
            schedule, tracker = self._resolve_theory_cap_violations(schedule, tracker)

            # Smoothing Phase (minimize standard deviation of daily subject frequencies)
            elapsed = time.time() - start_time
            if min_runtime <= 0.0:
                target_time = elapsed + 0.05
            elif elapsed < min_runtime:
                target_time = max(elapsed + 0.5, min_runtime)
            else:
                target_time = min(elapsed + 0.5, min_runtime + 0.7)
            schedule, tracker = self._run_smoothing_phase(
                schedule, tracker, start_time, target_time
            )

            # Final resolution pass & clean up optimization
            schedule, tracker = self._resolve_theory_cap_violations(schedule, tracker)
            schedule, tracker = self._hill_climbing(schedule, tracker, iterations=100)

            hard_v = self._count_hard_violations(schedule)
            soft_s = self._calculate_soft_score(schedule, tracker)
            fitness = self._calculate_fitness(hard_v, soft_s)
            pref_breached = self._is_any_pref_slot_breached(schedule)

            is_valid = (hard_v == 0) and (not pref_breached)

            if is_valid:
                if fitness > best_valid_fitness:
                    best_valid_schedule = schedule
                    best_valid_tracker = tracker
                    best_valid_fitness = fitness
                    best_valid_soft = soft_s
            else:
                if (best_any_schedule is None or 
                    hard_v < best_any_hard or 
                    (hard_v == best_any_hard and fitness > best_any_fitness)):
                    best_any_schedule = schedule
                    best_any_tracker = tracker
                    best_any_fitness = fitness
                    best_any_hard = hard_v
                    best_any_soft = soft_s

            # Enforce strict background computation duration:
            # - Loop must run for at least min_runtime seconds.
            # - If we have a valid schedule, we can break.
            # - If we do not have a valid schedule, we keep trying up to min_runtime + 0.8s elapsed time before giving up.
            time_elapsed = time.time() - start_time
            if time_elapsed >= min_runtime:
                if best_valid_schedule is not None or time_elapsed >= (min_runtime + 0.8):
                    break

        # Select the best schedule found
        if best_valid_schedule is not None:
            final_schedule = best_valid_schedule
            final_tracker = best_valid_tracker
            final_fitness = best_valid_fitness
            final_hard = 0
            final_soft = best_valid_soft
        else:
            final_schedule = best_any_schedule
            final_tracker = best_any_tracker
            final_fitness = best_any_fitness
            final_hard = best_any_hard
            final_soft = best_any_soft

        # Ensure we always meet the minimum runtime window
        elapsed = time.time() - start_time
        if elapsed < min_runtime:
            time.sleep(min_runtime - elapsed)

        # Final fitness recalculation
        final_hard = self._count_hard_violations(final_schedule)
        final_soft = self._calculate_soft_score(final_schedule, final_tracker)
        final_fitness = self._calculate_fitness(final_hard, final_soft)

        generation_time = time.time() - start_time

        # Populate violation reasons on the best schedule entries
        self._populate_violation_reasons(final_schedule)

        # Collect violation counts
        violation_details = {}
        for entry in final_schedule:
            if entry.violation_reason:
                violation_details[entry.violation_reason] = violation_details.get(entry.violation_reason, 0) + 1

        # Convert to dicts
        result = [entry.to_dict() for entry in final_schedule]

        return result, final_fitness, final_hard, final_soft, generation_time, violation_details


    @property
    def lunch_after(self) -> int:
        return CONFIG_PARAMS.get("lunch_after", 4)

    @property
    def short_break_after(self) -> int:
        return CONFIG_PARAMS.get("short_break_after", 0)

    @property
    def short_break_2_after(self) -> int:
        return CONFIG_PARAMS.get("short_break_2_after", 0)

    def _is_block_crossing_breaks(self, start_slot: int, block_size: int) -> bool:
        """Check if a block of slots intersects any active lunch or short breaks."""
        if block_size <= 1:
            return False
            
        breaks = []
        if self.lunch_after > 0:
            breaks.append(self.lunch_after)
        if self.short_break_after > 0:
            breaks.append(self.short_break_after)
        if self.short_break_2_after > 0:
            breaks.append(self.short_break_2_after)
            
        for k in breaks:
            # break is between k-1 and k (0-indexed)
            if start_slot <= k - 1 < start_slot + block_size - 1:
                return True
        return False

    def _build_tasks(self) -> List[ScheduleTask]:
        """Create all scheduling tasks from class-subject assignments."""
        tasks = []
        for class_id, subjects in self.class_subject_map.items():
            for subject_id, hours in subjects:
                # Find matching faculty assignment for this specific class and subject
                matching_fs = None
                if hasattr(self, 'faculty_subjects') and self.faculty_subjects:
                    for fs in self.faculty_subjects:
                        if fs.get("subject_id") == subject_id and fs.get("class_id") == class_id:
                            matching_fs = fs
                            break
                    
                    # If no class-specific assignment, find general assignment for this subject
                    if not matching_fs:
                        for fs in self.faculty_subjects:
                            if fs.get("subject_id") == subject_id and fs.get("class_id") is None:
                                matching_fs = fs
                                break

                # Fallback to the first eligible faculty if no specific record found
                if not matching_fs:
                    eligible = self.subject_faculty_map.get(subject_id, [])
                    if not eligible:
                        continue
                    faculty_id = eligible[0]
                    preferred_day = None
                    preferred_period = None
                    preference_type = "none"
                else:
                    faculty_id = matching_fs["faculty_id"]
                    preferred_day = matching_fs.get("preferred_day")
                    preferred_period = matching_fs.get("preferred_period") if matching_fs.get("preferred_period") is not None else matching_fs.get("preferred_slot")
                    
                    # Robust parsing of string period representation (e.g. 'PERIOD 4' or 'PERIOD 5') to integer index
                    if isinstance(preferred_period, str):
                        preferred_period = preferred_period.strip().upper()
                        if "PERIOD" in preferred_period:
                            try:
                                preferred_period = int(preferred_period.replace("PERIOD", "").strip()) - 1
                            except ValueError:
                                pass
                                
                    preference_type = matching_fs.get("preference_type") or "none"
                    if preferred_period is not None and preferred_period != "NONE" and preferred_period != "":
                        if preference_type == "none" or preference_type == "":
                            preference_type = "specific"
                    else:
                        preferred_period = None

                subject_info = self.subjects.get(subject_id, {})
                is_lab = subject_info.get("subject_type", "").lower() in ("lab", "project")

                if is_lab:
                    # Determine target hours per day for lab
                    lab_hrs_day = subject_info.get("hours_per_day")
                    if lab_hrs_day is None or lab_hrs_day <= 0:
                        lab_hrs_day = 2
                    
                    # Use the weekly hours directly from the Class-Subject assignment row
                    # (no longer overriding from subject_info)
                    
                    # Group into blocks of size lab_hrs_day
                    remaining = hours
                    while remaining > 0:
                        # Ensure lab sessions are always full blocks of lab_hrs_day to prevent
                        # short-changing or splitting the lab periods.
                        b_size = lab_hrs_day
                        tasks.append(ScheduleTask(
                            class_id=class_id,
                            subject_id=subject_id,
                            faculty_id=faculty_id,
                            is_lab=is_lab,
                            preferred_day=preferred_day,
                            preferred_period=preferred_period,
                            preference_type=preference_type,
                            block_size=b_size
                        ))
                        remaining -= b_size
                else:
                    for h_idx in range(hours):
                        tasks.append(ScheduleTask(
                            class_id=class_id,
                            subject_id=subject_id,
                            faculty_id=faculty_id,
                            is_lab=is_lab,
                            preferred_day=preferred_day,
                            preferred_period=preferred_period,
                            preference_type=preference_type,
                            block_size=1,
                            hour_index=h_idx
                        ))
        return tasks

    def is_block_available(self, tracker: OccupancyTracker, faculty_id: int, room_id: int, class_id: int,
                           day: int, start_slot: int, block_size: int, subject_id: Optional[int] = None, is_lab: bool = False) -> bool:
        num_slots = len(self.time_slots)
        
        # Check if the block goes out of bounds for the day
        if start_slot + block_size > num_slots:
            return False
            
        # Check if block crosses any active breaks
        if self._is_block_crossing_breaks(start_slot, block_size):
            return False

        # If it's a Lab subject, strictly force distinct days:
        if is_lab and subject_id is not None:
            if tracker.get_class_subject_day_count(class_id, subject_id, day) > 0:
                return False

        # If it's a Theory subject, enforce a hard limit of max 2 hours per day:
        if not is_lab and subject_id is not None:
            sub_info = self.subjects.get(subject_id, {})
            if sub_info.get("subject_type", "").lower() == "theory":
                current_count = tracker.get_class_subject_day_count(class_id, subject_id, day)
                if current_count + block_size > 2:
                    return False
                
        # Check occupancy for each slot in the block
        for slot in range(start_slot, start_slot + block_size):
            if not tracker.is_available(faculty_id, room_id, class_id, day, slot, subject_id):
                return False
                
        return True

    def _score_block_slot(self, task: ScheduleTask, room_id: int,
                          day: int, start_slot: int, block_size: int, tracker: OccupancyTracker) -> float:
        total_score = 0.0
        for slot in range(start_slot, start_slot + block_size):
            total_score += self._score_slot(task, room_id, day, slot, tracker)
        return total_score / block_size

    def _greedy_construction(self) -> Tuple[List[ScheduleEntry], OccupancyTracker]:
        """
        Phase 1: Greedy construction with strict pre-allocation of preferred slots.
        """
        tasks = self._build_tasks()
        
        tracker = OccupancyTracker(
            time_slots=self.time_slots,
            common_subjects=self.common_subjects,
            room_id_to_name=self.room_id_to_name
        )
        schedule: List[ScheduleEntry] = []
        common_scheduled_slots = {} # (subject_id, hour_index) -> (day, slot, room_id)
        
        scheduled_tasks = set()
        
        # --- PASS 1: Strict Pre-Allocation of Specific Preferred Slots ---
        pref_tasks = [t for t in tasks if t.preference_type == "specific" and (t.preferred_period is not None or t.preferred_day is not None)]
        
        # Sort pref_tasks so that common subjects or tasks with fewer eligible rooms are scheduled first
        pref_tasks.sort(key=lambda t: (
            -int(t.subject_id in self.common_subjects),
            -int(t.is_lab),
            len(self.subject_faculty_map.get(t.subject_id, []))
        ))
        
        for task in pref_tasks:
            if task in scheduled_tasks:
                continue
                
            is_common_sub = task.subject_id in self.common_subjects
            
            # If common subject and already scheduled, sync it
            if is_common_sub and (task.subject_id, task.hour_index) in common_scheduled_slots:
                day, slot, room_id = common_scheduled_slots[(task.subject_id, task.hour_index)]
                entry = ScheduleEntry(
                    class_id=task.class_id,
                    subject_id=task.subject_id,
                    faculty_id=task.faculty_id,
                    room_id=room_id,
                    day=day,
                    time_slot=slot,
                )
                schedule.append(entry)
                tracker.occupy(task.faculty_id, room_id, task.class_id,
                              task.subject_id, day, slot)
                scheduled_tasks.add(task)
                continue
                
            if is_common_sub:
                target_classes = [cid for cid, subs in self.class_subject_map.items() if any(s[0] == task.subject_id for s in subs)]
            else:
                target_classes = [task.class_id]
                
            eligible_rooms = self._get_eligible_rooms(set(target_classes), task.subject_id, task.is_lab)
            if not eligible_rooms:
                continue
                
            # Filter days and periods to the preferred ones
            allowed_days = [task.preferred_day] if task.preferred_day is not None else list(range(len(self.days)))
            allowed_slots = [task.preferred_period] if task.preferred_period is not None else list(range(len(self.time_slots) - task.block_size + 1))
            
            # We want to find a day and slot from the preferred options that is COMPLETELY free (no clash)
            free_options = []
            for day in allowed_days:
                for slot in allowed_slots:
                    if self._is_block_crossing_breaks(slot, task.block_size):
                        continue
                    # Check if class, faculty, and room are free
                    if not self._is_faculty_free_for_block(tracker, task.faculty_id, day, slot, task.block_size, task.subject_id):
                        continue
                    # Room check: find a room that is free
                    suitable_rooms = []
                    for r in eligible_rooms:
                        room_free = not any(tracker.room_slots.get((r["name"], day, slot + offset)) for offset in range(task.block_size))
                        if room_free:
                            suitable_rooms.append(r)
                    if not suitable_rooms:
                        continue
                    # Class check:
                    classes_free = True
                    for cid in target_classes:
                        for offset in range(task.block_size):
                            if tracker.class_slots.get((cid, day, slot + offset)):
                                classes_free = False
                                break
                        if not classes_free:
                            break
                    if classes_free:
                        free_options.append((day, slot, suitable_rooms))
            
            if free_options:
                scored_options = []
                for day, slot, rooms in free_options:
                    for r in rooms:
                        score = self._score_block_slot(task, r["id"], day, slot, task.block_size, tracker)
                        scored_options.append((day, slot, r["id"], score))
                scored_options.sort(key=lambda x: -x[3])
                top_n = max(1, len(scored_options) // 5)
                chosen = random.choice(scored_options[:top_n])
                day, slot, room_id, _ = chosen
                
                # Record it
                if is_common_sub:
                    common_scheduled_slots[(task.subject_id, task.hour_index)] = (day, slot, room_id)
                    
                for offset in range(task.block_size):
                    entry = ScheduleEntry(
                        class_id=task.class_id,
                        subject_id=task.subject_id,
                        faculty_id=task.faculty_id,
                        room_id=room_id,
                        day=day,
                        time_slot=slot + offset,
                    )
                    schedule.append(entry)
                    tracker.occupy(task.faculty_id, room_id, task.class_id, task.subject_id, day, slot + offset)
                
                scheduled_tasks.add(task)
                if is_common_sub:
                    for t in tasks:
                        if t.subject_id == task.subject_id and t.hour_index == task.hour_index:
                            scheduled_tasks.add(t)

        # --- PASS 2: Schedule Remaining Tasks (Randomized & Scattered) ---
        remaining_tasks = [t for t in tasks if t not in scheduled_tasks]
        
        # Sort remaining tasks so that labs or tighter faculty constraints are scheduled first
        remaining_tasks.sort(key=lambda t: (
            -int(t.is_lab),
            len(self.subject_faculty_map.get(t.subject_id, []))
        ))
        
        for task in remaining_tasks:
            if task in scheduled_tasks:
                continue
                
            is_common_sub = task.subject_id in self.common_subjects
            
            # If common subject and already scheduled, sync it
            if is_common_sub and (task.subject_id, task.hour_index) in common_scheduled_slots:
                day, slot, room_id = common_scheduled_slots[(task.subject_id, task.hour_index)]
                entry = ScheduleEntry(
                    class_id=task.class_id,
                    subject_id=task.subject_id,
                    faculty_id=task.faculty_id,
                    room_id=room_id,
                    day=day,
                    time_slot=slot,
                )
                schedule.append(entry)
                tracker.occupy(task.faculty_id, room_id, task.class_id, task.subject_id, day, slot)
                scheduled_tasks.add(task)
                continue
                
            if is_common_sub:
                target_classes = [cid for cid, subs in self.class_subject_map.items() if any(s[0] == task.subject_id for s in subs)]
            else:
                target_classes = [task.class_id]
                
            eligible_rooms = self._get_eligible_rooms(set(target_classes), task.subject_id, task.is_lab)
            if not eligible_rooms:
                continue
                
            allowed_days = list(range(len(self.days)))
            allowed_slots = list(range(len(self.time_slots) - task.block_size + 1))
            
            day_slot_room_options = []
            for day in allowed_days:
                for slot in allowed_slots:
                    for room in eligible_rooms:
                        day_slot_room_options.append((day, slot, room))
            random.shuffle(day_slot_room_options)
            
            slot_options = []
            for day, slot, room in day_slot_room_options:
                all_available = True
                for cid in target_classes:
                    if not self.is_block_available(tracker, task.faculty_id, room["id"],
                                               cid, day, slot, task.block_size,
                                               subject_id=task.subject_id, is_lab=task.is_lab):
                        all_available = False
                        break
                if all_available:
                    score = self._score_block_slot(task, room["id"], day, slot, task.block_size, tracker)
                    slot_options.append((day, slot, room["id"], score))
                    
            if slot_options:
                slot_options.sort(key=lambda x: -x[3])
                top_n = max(1, len(slot_options) // 5)
                chosen = random.choice(slot_options[:top_n])
                day, slot, room_id, _ = chosen
            else:
                # Fallback check (clashes allowed as last resort)
                free_slots = []
                num_slots = len(self.time_slots)
                
                days_to_check = list(range(len(self.days)))
                random.shuffle(days_to_check)
                
                for d in days_to_check:
                    if task.is_lab and any(tracker.get_class_subject_day_count(cid, task.subject_id, d) > 0 for cid in target_classes):
                        continue
                        
                    slots_to_check = []
                    for s in range(num_slots - task.block_size + 1):
                        if not self._is_block_crossing_breaks(s, task.block_size):
                            slots_to_check.append(s)
                            
                    if not slots_to_check:
                        slots_to_check = list(range(num_slots - task.block_size + 1))
                        
                    random.shuffle(slots_to_check)
                    
                    for s in slots_to_check:
                        classes_free = True
                        for cid in target_classes:
                            for offset in range(task.block_size):
                                if tracker.class_slots.get((cid, d, s + offset)):
                                    classes_free = False
                                    break
                            if not classes_free:
                                break
                        if classes_free:
                            free_slots.append((d, s))
                            
                scored_free_slots = []
                if free_slots:
                    for d, s in free_slots:
                        if not self._is_faculty_free_for_block(tracker, task.faculty_id, d, s, task.block_size, task.subject_id):
                            continue
                        score = 0
                        free_rooms = [r for r in eligible_rooms if not any(tracker.room_slots.get((r["name"], d, s + offset)) for offset in range(task.block_size))]
                        faculty_free = not any(tracker.faculty_slots.get((task.faculty_id, d, s + offset)) for offset in range(task.block_size))
                        
                        if faculty_free:
                            score += 10
                        if free_rooms:
                            score += 5
                            
                        scored_free_slots.append((d, s, free_rooms, score))
                        
                if scored_free_slots:
                    scored_free_slots.sort(key=lambda x: -x[3])
                    chosen_day, chosen_slot, free_rooms, _ = scored_free_slots[0]
                    day = chosen_day
                    slot = chosen_slot
                    room_id = free_rooms[0]["id"] if free_rooms else random.choice(eligible_rooms)["id"]
                else:
                    overlaps_by_slot = []
                    allowed_fallback_days = list(range(len(self.days)))
                    random.shuffle(allowed_fallback_days)
                    
                    for d in allowed_fallback_days:
                        slots_pool = list(range(num_slots - task.block_size + 1))
                        random.shuffle(slots_pool)
                        for s in slots_pool:
                            if not self._is_faculty_free_for_block(tracker, task.faculty_id, d, s, task.block_size, task.subject_id):
                                continue
                            overlaps = sum(1 for cid in target_classes for offset in range(task.block_size) if tracker.class_slots.get((cid, d, s + offset)))
                            overlaps_by_slot.append((d, s, overlaps))
                            
                    if overlaps_by_slot:
                        overlaps_by_slot.sort(key=lambda x: x[2])
                        day, slot, _ = overlaps_by_slot[0]
                        room_id = random.choice(eligible_rooms)["id"]
                    else:
                        continue
                        
            # Schedule the entry
            if is_common_sub:
                common_scheduled_slots[(task.subject_id, task.hour_index)] = (day, slot, room_id)
                
            for offset in range(task.block_size):
                entry = ScheduleEntry(
                    class_id=task.class_id,
                    subject_id=task.subject_id,
                    faculty_id=task.faculty_id,
                    room_id=room_id,
                    day=day,
                    time_slot=slot + offset,
                )
                schedule.append(entry)
                tracker.occupy(task.faculty_id, room_id, task.class_id, task.subject_id, day, slot + offset)
                
            scheduled_tasks.add(task)
            if is_common_sub:
                for t in tasks:
                    if t.subject_id == task.subject_id and t.hour_index == task.hour_index:
                        scheduled_tasks.add(t)
                        
        self._backfill_empty_slots(schedule, tracker)
        return schedule, tracker

    def _score_slot(self, task: ScheduleTask, room_id: int,
                    day: int, slot: int, tracker: OccupancyTracker) -> float:
        """Score a potential slot assignment based on soft constraints."""
        score = 50.0  # Base score

        # S1: Prefer fewer gaps for the class
        class_lectures = tracker.get_class_lectures_on_day(task.class_id, day)
        if class_lectures > 0 and class_lectures < 5:
            score += 10  # Cluster classes together
        if class_lectures >= 5:
            score -= 15  # Too many on one day

        # S2: Limit continuous lectures for faculty
        faculty_load = tracker.get_faculty_lectures_on_day(task.faculty_id, day)
        faculty_max = self.faculty.get(task.faculty_id, {}).get("max_hours_per_day", 6)
        if faculty_load >= faculty_max:
            score -= 30  # Exceeds daily limit
        elif faculty_load >= faculty_max - 1:
            score -= 10  # Near limit

        # Subject daily hours limit constraint
        subject_info = self.subjects.get(task.subject_id, {})
        is_lab_sub = subject_info.get("subject_type") in ("lab", "project")
        
        num_days = max(1, len(self.days))
        hours_per_week = next((hrs for sid, hrs in self.class_subject_map.get(task.class_id, []) if sid == task.subject_id), 3)
        min_required_per_day = (hours_per_week + num_days - 1) // num_days
        if is_lab_sub:
            max_h_day = subject_info.get("hours_per_day") if subject_info.get("hours_per_day") is not None and subject_info.get("hours_per_day") > 0 else 2
            max_h_day = max(max_h_day, min_required_per_day)
        else:
            db_max_h = subject_info.get("hours_per_day", 2)
            max_h_day = 2 if (db_max_h == 7 or db_max_h is None or db_max_h <= 0) else db_max_h
            max_h_day = max(max_h_day, min_required_per_day)
            
        current_day_count = tracker.get_class_subject_day_count(task.class_id, task.subject_id, day)
        
        if is_lab_sub:
            # Labs: Block requirement is strict. If scheduled on a day, it must not exceed max_h_day.
            if current_day_count >= max_h_day:
                score -= 100.0  # Strict block allocation restriction
            elif current_day_count > 0:
                # Lab already has some periods scheduled on this day, but not full block
                score -= 80.0
        else:
            # Theory: Flexible soft constraint / maximum cap.
            if current_day_count >= max_h_day:
                score -= 30.0  # Moderate penalty for exceeding cap
            elif current_day_count >= 2:
                score -= 1000.0  # Hard penalty to prevent scheduling 3rd hour
            elif current_day_count > 0:
                score -= 10.0  # Mild penalty for scheduling same theory subject twice on a day

        # S4: Prefer morning slots for theory, afternoon for labs
        if task.is_lab and slot >= self.afternoon_threshold:  # Afternoon slots
            score += 5
        elif not task.is_lab and slot < self.afternoon_threshold:  # Morning slots
            score += 5

        # S5: Avoid Saturday overload (keep it light)
        if day == 5:  # Saturday
            if class_lectures >= 2:
                score -= 15


        # S7: Preferred day/period constraints
        pref_type = getattr(task, 'preference_type', 'none') or 'none'
        if pref_type == "morning":
            if slot < self.afternoon_threshold:
                score += 100.0
            if task.preferred_day is not None and task.preferred_day == day:
                score += 100.0
        elif pref_type == "afternoon":
            if slot >= self.afternoon_threshold:
                score += 100.0
            if task.preferred_day is not None and task.preferred_day == day:
                score += 100.0
        elif pref_type == "specific":
            if task.preferred_day is not None and task.preferred_day == day:
                score += 500.0
            if task.preferred_period is not None and task.preferred_period == slot:
                score += 1000.0

        return score

    def _get_block(self, schedule: List[ScheduleEntry], entry: ScheduleEntry) -> List[ScheduleEntry]:
        subject_info = self.subjects.get(entry.subject_id, {})
        is_common = subject_info.get("is_common", False)
        if is_common:
            return [
                e for e in schedule
                if e.subject_id == entry.subject_id and e.day == entry.day and e.time_slot == entry.time_slot
            ]

        is_lab = subject_info.get("subject_type") in ("lab", "project")
        if not is_lab:
            return [entry]
        
        day_entries = [
            e for e in schedule
            if e.class_id == entry.class_id and e.subject_id == entry.subject_id and e.day == entry.day
        ]
        day_entries.sort(key=lambda x: x.time_slot)
        
        # Segment consecutive slots
        segments = []
        current_segment = []
        for e in day_entries:
            if not current_segment:
                current_segment.append(e)
            else:
                if e.time_slot == current_segment[-1].time_slot + 1:
                    current_segment.append(e)
                else:
                    segments.append(current_segment)
                    current_segment = [e]
        if current_segment:
            segments.append(current_segment)
            
        # Find segment containing entry and partition to hours_per_day block size
        for seg in segments:
            if entry in seg:
                max_h_day = subject_info.get("hours_per_day") if subject_info.get("hours_per_day") is not None and subject_info.get("hours_per_day") > 0 else 2
                if len(seg) > max_h_day:
                    idx = seg.index(entry)
                    start_idx = (idx // max_h_day) * max_h_day
                    return seg[start_idx : start_idx + max_h_day]
                return seg
                
        return [entry]

    def _release_block(self, tracker: OccupancyTracker, block: List[ScheduleEntry]):
        for e in block:
            tracker.release(e.faculty_id, e.room_id, e.class_id, e.subject_id, e.day, e.time_slot)

    def _occupy_block(self, tracker: OccupancyTracker, block: List[ScheduleEntry], day: int, start_slot: int, room_id: int):
        for i, e in enumerate(block):
            e.day = day
            e.time_slot = start_slot + i
            e.room_id = room_id
            tracker.occupy(e.faculty_id, e.room_id, e.class_id, e.subject_id, e.day, e.time_slot)

    def _is_faculty_free_for_block(self, tracker: OccupancyTracker, faculty_id: int, day: int, start_slot: int, block_size: int, subject_id: int) -> bool:
        for slot in range(start_slot, start_slot + block_size):
            f_sub = tracker.faculty_slots.get((faculty_id, day, slot))
            if f_sub is not None:
                if subject_id not in self.common_subjects or f_sub != subject_id:
                    return False
        return True

    def _get_faculty_for_class_subject(self, class_id: int, subject_id: int) -> Optional[int]:
        if hasattr(self, 'faculty_subjects') and self.faculty_subjects:
            for fs in self.faculty_subjects:
                if fs.get("subject_id") == subject_id and fs.get("class_id") == class_id:
                    return fs["faculty_id"]
            for fs in self.faculty_subjects:
                if fs.get("subject_id") == subject_id and fs.get("class_id") is None:
                    return fs["faculty_id"]
        eligible = self.subject_faculty_map.get(subject_id, [])
        if eligible:
            return eligible[0]
        return None

    def _backfill_empty_slots(self, schedule: List[ScheduleEntry], tracker: OccupancyTracker):
        """
        Scan for empty slots and force-fill them using non-clashing theory subjects
        and free faculty and rooms.
        """
        for class_id in list(self.classes.keys()):
            # Find all empty slots for this class
            empty_slots = []
            for day in range(len(self.days)):
                for slot in range(len(self.time_slots)):
                    if tracker.class_slots.get((class_id, day, slot)) is None:
                        empty_slots.append((day, slot))
            
            if not empty_slots:
                continue
                
            # Pool of theory subjects for this class
            theory_subjects = []
            for sid, _ in self.class_subject_map.get(class_id, []):
                sub = self.subjects.get(sid)
                if sub and sub.get("subject_type", "").lower() not in ("lab", "project"):
                    theory_subjects.append(sid)
            
            # Avoid synchronization issues by prioritizing non-common theory subjects
            non_common_theory_sids = [sid for sid in theory_subjects if sid not in self.common_subjects]
            candidate_sids = non_common_theory_sids if non_common_theory_sids else theory_subjects
            
            # Sort to prioritize placeholders (hours_per_week == 7 and hours_per_day == 7)
            candidate_sids.sort(key=lambda sid: 0 if (self.subjects[sid].get("hours_per_week") == 7 and self.subjects[sid].get("hours_per_day") == 7) else 1)
            
            if not candidate_sids:
                continue
                
            # Backtracking function to fill empty slots
            def backtrack(slot_idx: int) -> bool:
                if slot_idx == len(empty_slots):
                    return True
                    
                day, slot = empty_slots[slot_idx]
                
                # Try each candidate subject
                for subject_id in candidate_sids:
                    faculty_id = self._get_faculty_for_class_subject(class_id, subject_id)
                    if faculty_id is None:
                        continue
                        
                    # Check if faculty is free at this slot
                    is_busy_in_tracker = tracker.faculty_slots.get((faculty_id, day, slot)) is not None
                    is_busy_in_schedule = any(e.faculty_id == faculty_id and e.day == day and e.time_slot == slot for e in schedule)
                    
                    if is_busy_in_tracker or is_busy_in_schedule:
                        allowed = False
                        if subject_id in self.common_subjects:
                            existing_sub = tracker.faculty_slots.get((faculty_id, day, slot))
                            if existing_sub == subject_id:
                                allowed = True
                        if not allowed:
                            continue
                            
                    # Enforce theory cap constraint (max 2 hours of a theory subject per day)
                    if tracker.get_class_subject_day_count(class_id, subject_id, day) >= 2:
                        continue
                        
                    # Find an available room
                    eligible_rooms = self._get_eligible_rooms({class_id}, subject_id, is_lab=False)
                    found_room_id = None
                    for r in eligible_rooms:
                        if tracker.room_slots.get((r["name"], day, slot)) is None:
                            found_room_id = r["id"]
                            break
                            
                    if found_room_id is None:
                        continue
                        
                    # Tentatively occupy
                    entry = ScheduleEntry(
                        class_id=class_id,
                        subject_id=subject_id,
                        faculty_id=faculty_id,
                        room_id=found_room_id,
                        day=day,
                        time_slot=slot
                    )
                    schedule.append(entry)
                    tracker.occupy(faculty_id, found_room_id, class_id, subject_id, day, slot)
                    
                    # Update resolved hours in class_subject_map to avoid weekly hours constraint violations
                    map_idx = -1
                    for idx, (sid, hrs) in enumerate(self.class_subject_map[class_id]):
                        if sid == subject_id:
                            map_idx = idx
                            break
                    if map_idx != -1:
                        sid, hrs = self.class_subject_map[class_id][map_idx]
                        self.class_subject_map[class_id][map_idx] = (sid, hrs + 1)
                        
                    if backtrack(slot_idx + 1):
                        return True
                        
                    # Backtrack: revert occupation and decrement hours
                    if map_idx != -1:
                        sid, hrs = self.class_subject_map[class_id][map_idx]
                        self.class_subject_map[class_id][map_idx] = (sid, hrs - 1)
                        
                    tracker.release(faculty_id, found_room_id, class_id, subject_id, day, slot)
                    schedule.pop()
                    
                return False
                
            backtrack(0)

    def _is_room_class_permitted(self, room: dict, class_ids: set) -> bool:
        # Check assigned_classes restriction
        assigned_classes_str = room.get("assigned_classes")
        if assigned_classes_str:
            try:
                assigned_ids = [int(x.strip()) for x in str(assigned_classes_str).split(",") if x.strip().isdigit()]
                if assigned_ids:
                    # ALL classes using the room must be permitted
                    if not all(cid in assigned_ids for cid in class_ids):
                        return False
            except Exception:
                pass

        # Check belongs_to_class_id restriction
        belongs_class = room.get("belongs_to_class_id")
        if belongs_class is not None:
            if not all(cid == belongs_class for cid in class_ids):
                return False

        return True

    def _is_room_permitted_for_classes(self, room: dict, class_ids: set, subject_id: int) -> bool:
        # Check lab vs theory
        subject_info = self.subjects.get(subject_id, {})
        is_lab = subject_info.get("subject_type") in ("lab", "project")
        if is_lab:
            if not room.get("is_lab"):
                return False
        else:
            if room.get("is_lab"):
                return False

        # Check class permission
        if not self._is_room_class_permitted(room, class_ids):
            return False

        # Check associated_subject_id restriction
        assoc_sub = room.get("associated_subject_id")
        if assoc_sub is not None and subject_id != assoc_sub:
            return False

        return True

    def _get_eligible_rooms(self, class_ids: set, subject_id: int, is_lab: bool) -> List[dict]:
        raw_eligible = self.lab_rooms if is_lab and self.lab_rooms else (self.theory_rooms if not is_lab and self.theory_rooms else self.rooms)
        
        # Phase 1: Try to find a room that matches all constraints (class, subject, type)
        eligible = []
        for room in raw_eligible:
            if self._is_room_permitted_for_classes(room, class_ids, subject_id):
                eligible.append(room)
        
        if not eligible:
            # Phase 2: Fallback to rooms that are permitted for classes and type, even if subject is mismatch
            for room in raw_eligible:
                if self._is_room_class_permitted(room, class_ids):
                    eligible.append(room)
                    
        if not eligible:
            # Phase 3: Fallback to general rooms of correct type that are not restricted to any class
            for room in raw_eligible:
                if not room.get("assigned_classes") and room.get("belongs_to_class_id") is None:
                    eligible.append(room)
                    
        if not eligible:
            # Absolute fallback to raw eligible (as a last resort if all rooms are restricted to other classes)
            eligible = raw_eligible
            
        return eligible

    def _is_room_suitable(self, subject_id: int, room_id: int) -> bool:
        subject_info = self.subjects.get(subject_id, {})
        is_lab = subject_info.get("subject_type") in ("lab", "project")
        room = next((r for r in self.rooms if r["id"] == room_id), None)
        if not room:
            return False
        if is_lab:
            return room.get("is_lab", False) or not self.lab_rooms
        else:
            return not room.get("is_lab", False) or not self.theory_rooms

    def _is_session_boundary_ok(self, subject_id: int, start_slot: int, block_size: int) -> bool:
        subject_info = self.subjects.get(subject_id, {})
        is_lab = subject_info.get("subject_type") in ("lab", "project")
        if not is_lab:
            return True
            
        num_slots = len(self.time_slots)
        if start_slot + block_size > num_slots:
            return False
            
        return not self._is_block_crossing_breaks(start_slot, block_size)

    def _hill_climbing(self, schedule: List[ScheduleEntry],
                       tracker: OccupancyTracker,
                       iterations: int = 500) -> Tuple[List[ScheduleEntry], OccupancyTracker]:
        """
        Phase 2: Hill climbing optimization.
        Iteratively swaps or moves blocks to improve fitness.
        """
        if len(schedule) < 2:
            return schedule, tracker

        current_hard = self._count_hard_violations(schedule)
        current_soft = self._calculate_soft_score(schedule, tracker)
        current_fitness = self._calculate_fitness(current_hard, current_soft)

        no_improvement_count = 0
        max_no_improvement = iterations // 4
        num_slots = len(self.time_slots)
        lunch_after = self.lunch_after

        for i in range(iterations):
            # Select a random block to move/swap
            idx1 = random.randrange(len(schedule))
            e1 = schedule[idx1]
            block1 = self._get_block(schedule, e1)
            is_common_sub = block1[0].subject_id in self.common_subjects
            block_duration = 1 if is_common_sub else len(block1)
            L = len(block1)
            
            # Record original position
            old_pos1 = [(e.day, e.time_slot, e.room_id) for e in block1]
            
            # Get preferences for block1
            pref = self.pref_map.get((block1[0].class_id, block1[0].subject_id, block1[0].faculty_id))
            if not pref:
                pref = self.pref_map.get((None, block1[0].subject_id, block1[0].faculty_id))
                
            pref_type = "none"
            pref_day = None
            pref_period = None
            if pref:
                pref_type, pref_day, pref_period = pref

            # Select destination: random day (or preferred day)
            if pref_type == "specific" and pref_day is not None:
                D2 = pref_day
            else:
                D2 = random.randint(0, len(self.days) - 1)
            
            # Find valid slots that don't cross session boundary
            valid_slots = []
            for s in range(num_slots - block_duration + 1):
                if not self._is_block_crossing_breaks(s, block_duration):
                    valid_slots.append(s)
            
            # Limit destination slots to preferred period if strict
            if pref_type == "specific" and pref_period is not None:
                if pref_period in valid_slots:
                    valid_slots = [pref_period]
                else:
                    valid_slots = []

            if not valid_slots:
                continue
                
            S2 = random.choice(valid_slots)
            
            # Select a room at destination
            is_lab = self.subjects.get(block1[0].subject_id, {}).get("subject_type") in ("lab", "project")
            block_classes = {e.class_id for e in block1} if is_common_sub else {block1[0].class_id}
            eligible_rooms = self._get_eligible_rooms(block_classes, block1[0].subject_id, is_lab)
            
            if not eligible_rooms:
                continue
                
            room2 = random.choice(eligible_rooms)
            room2_id = room2["id"]
            
            # Find all entries in destination window (filtering by target classes if it's common to prevent cross-class leakage)
            if is_common_sub:
                block_classes = {e.class_id for e in block1}
                dest_entries = [
                    e for e in schedule
                    if e.day == D2 and S2 <= e.time_slot < S2 + block_duration and e.class_id in block_classes
                ]
            else:
                dest_entries = [
                    e for e in schedule
                    if e.day == D2 and S2 <= e.time_slot < S2 + block_duration
                ]
            
            # Filter out entries from block1 itself (if we are moving within the same day)
            dest_entries = [e for e in dest_entries if e not in block1]
            
            # Ensure any blocks in the destination are fully contained in the window
            skip_swap = False
            for de in dest_entries:
                de_pref = self.pref_map.get((de.class_id, de.subject_id, de.faculty_id))
                if not de_pref:
                    de_pref = self.pref_map.get((None, de.subject_id, de.faculty_id))
                if de_pref:
                    de_pref_type, de_pref_day, de_pref_period = de_pref
                    if de_pref_type == "specific":
                        de_match_day = (de_pref_day is None or de.day == de_pref_day)
                        de_match_period = (de_pref_period is None or de.time_slot == de_pref_period)
                        if de_match_day and de_match_period:
                            # It is currently satisfying preference, only swap if the new position also satisfies
                            target_day = old_pos1[0][0]
                            target_slot = old_pos1[0][1]
                            target_match_day = (de_pref_day is None or target_day == de_pref_day)
                            target_match_slot = (de_pref_period is None or target_slot == de_pref_period)
                            if not (target_match_day and target_match_slot):
                                skip_swap = True
                                break
                            
                de_block = self._get_block(schedule, de)
                # Check if this destination block is fully within the destination window
                for de_member in de_block:
                    if not (S2 <= de_member.time_slot < S2 + block_duration and de_member.day == D2):
                        skip_swap = True
                        break
                if skip_swap:
                    break
                    
            if skip_swap:
                continue
                
            # Record old positions of destination entries
            old_pos_dest = [(de.day, de.time_slot, de.room_id) for de in dest_entries]
            
            # Release both block1 and dest_entries from tracker
            self._release_block(tracker, block1)
            for de in dest_entries:
                tracker.release(de.faculty_id, de.room_id, de.class_id, de.subject_id, de.day, de.time_slot)
                
            # Temporarily occupy block1 at new position
            for idx, e in enumerate(block1):
                e.day = D2
                e.time_slot = S2 if is_common_sub else S2 + idx
                e.room_id = room2_id
                
            # Temporarily occupy dest_entries in the vacated spots of block1
            for idx, de in enumerate(dest_entries):
                de.day = old_pos1[0][0]
                de.time_slot = old_pos1[0][1] + (idx % block_duration)
                
            # Check availability of new positions for all elements in the tracker
            can_swap = True
            
            # Check block1
            for e in block1:
                if not tracker.is_available(e.faculty_id, e.room_id, e.class_id, e.day, e.time_slot, subject_id=e.subject_id):
                    can_swap = False
                    break
                    
            if can_swap:
                # Check dest_entries
                for de in dest_entries:
                    if not tracker.is_available(de.faculty_id, de.room_id, de.class_id, de.day, de.time_slot, subject_id=de.subject_id):
                        can_swap = False
                        break
                        
            if can_swap:
                # Check if swap violates any strict preferences of dest_entries
                for idx, de in enumerate(dest_entries):
                    de_pref = self.pref_map.get((de.class_id, de.subject_id, de.faculty_id))
                    if not de_pref:
                        de_pref = self.pref_map.get((None, de.subject_id, de.faculty_id))
                    if de_pref:
                        de_pref_type, de_pref_day, de_pref_period = de_pref
                        if de_pref_type == "specific":
                            target_day = old_pos1[0][0]
                            target_slot = old_pos1[0][1] + (idx % block_duration)
                            if de_pref_day is not None and de_pref_day != target_day:
                                can_swap = False
                                break
                            if de_pref_period is not None and de_pref_period != target_slot:
                                can_swap = False
                                break
                                
            if can_swap:
                # Re-occupy everyone in their new positions in the tracker
                for e in block1:
                    tracker.occupy(e.faculty_id, e.room_id, e.class_id, e.subject_id, e.day, e.time_slot)
                for de in dest_entries:
                    tracker.occupy(de.faculty_id, de.room_id, de.class_id, de.subject_id, de.day, de.time_slot)
                    
                # Evaluate new fitness
                new_hard = self._count_hard_violations(schedule)
                new_soft = self._calculate_soft_score(schedule, tracker)
                new_fitness = self._calculate_fitness(new_hard, new_soft)
                
                if new_fitness > current_fitness:
                    current_fitness = new_fitness
                    current_hard = new_hard
                    current_soft = new_soft
                    no_improvement_count = 0
                else:
                    # Revert and re-occupy original positions
                    # First release new positions
                    self._release_block(tracker, block1)
                    for de in dest_entries:
                        tracker.release(de.faculty_id, de.room_id, de.class_id, de.subject_id, de.day, de.time_slot)
                        
                    # Revert entries values
                    for idx, e in enumerate(block1):
                        e.day, e.time_slot, e.room_id = old_pos1[idx]
                    for idx, de in enumerate(dest_entries):
                        de.day, de.time_slot, de.room_id = old_pos_dest[idx]
                        
                    # Re-occupy original in tracker
                    for e in block1:
                        tracker.occupy(e.faculty_id, e.room_id, e.class_id, e.subject_id, e.day, e.time_slot)
                    for de in dest_entries:
                        tracker.occupy(de.faculty_id, de.room_id, de.class_id, de.subject_id, de.day, de.time_slot)
                        
                    no_improvement_count += 1
            else:
                # Revert entries values
                for idx, e in enumerate(block1):
                    e.day, e.time_slot, e.room_id = old_pos1[idx]
                for idx, de in enumerate(dest_entries):
                    de.day, de.time_slot, de.room_id = old_pos_dest[idx]
                    
                # Re-occupy in tracker
                for e in block1:
                    tracker.occupy(e.faculty_id, e.room_id, e.class_id, e.subject_id, e.day, e.time_slot)
                for de in dest_entries:
                    tracker.occupy(de.faculty_id, de.room_id, de.class_id, de.subject_id, de.day, de.time_slot)
                    
                no_improvement_count += 1

            if no_improvement_count >= max_no_improvement:
                break

            if current_fitness >= 98:
                break

        return schedule, tracker

    def _count_hard_violations(self, schedule: List[ScheduleEntry]) -> int:
        """Count the number of hard constraint violations."""
        violations = 0

        # Build slot occupation maps
        faculty_map: Dict[Tuple[int, int, int], List[int]] = {}
        room_map: Dict[Tuple[int, int, int], List[int]] = {}
        class_map: Dict[Tuple[int, int, int], int] = {}

        for entry in schedule:
            fkey = (entry.faculty_id, entry.day, entry.time_slot)
            if fkey not in faculty_map:
                faculty_map[fkey] = []
            faculty_map[fkey].append(entry.subject_id)

            # Group room overlap violations by room name instead of ID
            room = next((r for r in self.rooms if r["id"] == entry.room_id), None)
            room_name = room["name"] if room else str(entry.room_id)
            rkey = (room_name, entry.day, entry.time_slot)
            if rkey not in room_map:
                room_map[rkey] = []
            room_map[rkey].append(entry.subject_id)

            ckey = (entry.class_id, entry.day, entry.time_slot)
            class_map[ckey] = class_map.get(ckey, 0) + 1
            if class_map[ckey] > 1:
                violations += 1000

            # Check room restrictions violation on any room with the same name
            if room:
                same_named_rooms = [r for r in self.rooms if r["name"] == room_name]
                class_permitted = any(self._is_room_class_permitted(r, {entry.class_id}) for r in same_named_rooms)
                both_permitted = any(self._is_room_permitted_for_classes(r, {entry.class_id}, entry.subject_id) for r in same_named_rooms)
                if not class_permitted:
                    violations += 100
                elif not both_permitted:
                    violations += 5

        # Check for empty slots (gaps) in the timetable grid
        for class_id in self.classes.keys():
            for day in range(len(self.days)):
                for slot in range(len(self.time_slots)):
                    if (class_id, day, slot) not in class_map:
                        violations += 20

        # Check faculty overlaps
        for fkey, sids in faculty_map.items():
            if len(sids) > 1:
                first_sid = sids[0]
                if first_sid in self.common_subjects and all(sid == first_sid for sid in sids):
                    pass
                else:
                    violations += (len(sids) - 1) * 1000

        # Check room overlaps
        for rkey, sids in room_map.items():
            if len(sids) > 1:
                first_sid = sids[0]
                if first_sid in self.common_subjects and all(sid == first_sid for sid in sids):
                    pass
                else:
                    violations += (len(sids) - 1) * 1000

        # Synchronization check for common subjects
        class_subject_entries: Dict[Tuple[int, int], List[ScheduleEntry]] = {}
        for entry in schedule:
            if entry.subject_id in self.common_subjects:
                key = (entry.class_id, entry.subject_id)
                if key not in class_subject_entries:
                    class_subject_entries[key] = []
                class_subject_entries[key].append(entry)

        common_slots_by_hour: Dict[Tuple[int, int], Set[Tuple[int, int]]] = {}
        for (class_id, subject_id), entries in class_subject_entries.items():
            entries.sort(key=lambda e: (e.day, e.time_slot))
            for hour_idx, entry in enumerate(entries):
                key = (subject_id, hour_idx)
                if key not in common_slots_by_hour:
                    common_slots_by_hour[key] = set()
                common_slots_by_hour[key].add((entry.day, entry.time_slot))

        for (subject_id, hour_idx), slot_set in common_slots_by_hour.items():
            if len(slot_set) > 1:
                violations += (len(slot_set) - 1) * 20

        # C4: Subject daily hour limit / block size check
        class_subject_day_map: Dict[Tuple[int, int, int], int] = {}
        for entry in schedule:
            key = (entry.class_id, entry.subject_id, entry.day)
            class_subject_day_map[key] = class_subject_day_map.get(key, 0) + 1
            
        for (cid, sid, day), count in class_subject_day_map.items():
            subject_info = self.subjects.get(sid, {})
            is_lab_sub = subject_info.get("subject_type") in ("lab", "project")
            
            hours_per_week = next((hrs for s_id, hrs in self.class_subject_map.get(cid, []) if s_id == sid), 3)
            num_days = max(1, len(self.days))
            min_required_per_day = (hours_per_week + num_days - 1) // num_days
            max_h_day = subject_info.get("hours_per_day") if subject_info.get("hours_per_day") is not None and subject_info.get("hours_per_day") > 0 else 2
            max_h_day = max(max_h_day, min_required_per_day)
            
            if is_lab_sub:
                # Labs: Strict mandatory block size. Must completely fulfill allocation if scheduled on a day.
                if count != max_h_day:
                    violations += abs(count - max_h_day)
            else:
                # Theory: Treated as a soft cap. No hard violations.
                pass

        # C7: Weekly hours constraint - strict equality for all subjects (labs, strict theories, resolved placeholder theories)
        class_subject_totals: Dict[Tuple[int, int], int] = {}
        for entry in schedule:
            key = (entry.class_id, entry.subject_id)
            class_subject_totals[key] = class_subject_totals.get(key, 0) + 1

        for class_id, subjects in self.class_subject_map.items():
            for subject_id, resolved_hours in subjects:
                actual_hours = class_subject_totals.get((class_id, subject_id), 0)
                if actual_hours != resolved_hours:
                    violations += abs(resolved_hours - actual_hours) * 10

        # C8: Dynamic equal split ceiling for placeholders
        for class_id, subjects in self.class_subject_map.items():
            placeholders = []
            lab_hours = 0
            known_theory_hours = 0
            
            for subject_id, resolved_hours in subjects:
                sub_info = self.subjects.get(subject_id, {})
                is_lab = sub_info.get("subject_type", "").lower() in ("lab", "project")
                if is_lab:
                    lab_hours += resolved_hours
                else:
                    is_placeholder = (
                        sub_info.get("hours_per_week") == 7 and 
                        sub_info.get("hours_per_day") == 7
                    )
                    if is_placeholder:
                        placeholders.append(subject_id)
                    else:
                        known_theory_hours += resolved_hours

            if placeholders:
                total_slots = len(self.days) * len(self.time_slots)
                remaining_slots = total_slots - (lab_hours + known_theory_hours)
                target = remaining_slots // len(placeholders)
                
                for subject_id in placeholders:
                    actual_hours = class_subject_totals.get((class_id, subject_id), 0)
                    if actual_hours > target + 1:
                        violations += (actual_hours - (target + 1)) * 1000

        # C9: Max consecutive theory constraint
        class_subject_day_slots: Dict[Tuple[int, int, int], List[int]] = {}
        for entry in schedule:
            sub_info = self.subjects.get(entry.subject_id, {})
            is_theory = sub_info.get("subject_type", "").lower() == "theory"
            if is_theory:
                key = (entry.class_id, entry.subject_id, entry.day)
                if key not in class_subject_day_slots:
                    class_subject_day_slots[key] = []
                class_subject_day_slots[key].append(entry.time_slot)

        for (cid, sid, day), slots in class_subject_day_slots.items():
            if len(slots) > 2:
                violations += (len(slots) - 2) * 1000

            if len(slots) > 1:
                slots.sort()
                consecutive = 1
                max_consecutive = 1
                for i in range(1, len(slots)):
                    if slots[i] == slots[i-1] + 1:
                        consecutive += 1
                        if consecutive > max_consecutive:
                            max_consecutive = consecutive
                    else:
                        consecutive = 1
                if max_consecutive > 2:
                    violations += (max_consecutive - 2) * 1000

        # C5: Lab Consecutiveness and Session Boundary
        lunch_after = self.lunch_after
        class_subject_day_entries = {}
        for entry in schedule:
            subject_info = self.subjects.get(entry.subject_id, {})
            if subject_info.get("subject_type") in ("lab", "project"):
                key = (entry.class_id, entry.subject_id, entry.day)
                if key not in class_subject_day_entries:
                    class_subject_day_entries[key] = []
                class_subject_day_entries[key].append(entry)
                
        for (cid, sid, day), entries in class_subject_day_entries.items():
            entries.sort(key=lambda x: x.time_slot)
            slots = [e.time_slot for e in entries]
            for idx in range(1, len(slots)):
                if slots[idx] != slots[0] + idx:
                    violations += 1
            min_slot = min(slots)
            block_size = len(slots)
            if self._is_block_crossing_breaks(min_slot, block_size):
                violations += 1

        # C6: Strict Preferred Period and Day constraint
        for entry in schedule:
            pref = self.pref_map.get((entry.class_id, entry.subject_id, entry.faculty_id))
            if not pref:
                pref = self.pref_map.get((None, entry.subject_id, entry.faculty_id))
            if pref:
                pref_type, pref_day, pref_period = pref
                if pref_type == "specific":
                    if pref_period is not None and entry.time_slot != pref_period:
                        violations += 1000
                    if pref_day is not None and entry.day != pref_day:
                        violations += 1000

        return violations

    def _calculate_soft_score(self, schedule: List[ScheduleEntry],
                               tracker: OccupancyTracker) -> float:
        """
        Calculate soft constraint satisfaction score (0-100).
        Higher is better.
        """
        if not schedule:
            return 0.0

        total_score = 0.0
        max_score = 0.0

        # ── S1: Faculty workload balance (25 pts) ──
        max_score += 25
        faculty_daily_loads: Dict[int, List[int]] = {}
        for entry in schedule:
            if entry.faculty_id not in faculty_daily_loads:
                faculty_daily_loads[entry.faculty_id] = [0] * len(self.days)
            faculty_daily_loads[entry.faculty_id][entry.day] += 1

        if faculty_daily_loads:
            balance_scores = []
            for fid, loads in faculty_daily_loads.items():
                max_h = self.faculty.get(fid, {}).get("max_hours_per_day", 6)
                over_limit = sum(1 for l in loads if l > max_h)
                variance = self._variance(loads)
                # Penalize over-limit and high variance
                f_score = max(0, 1.0 - over_limit * 0.3 - variance * 0.05)
                balance_scores.append(f_score)
            total_score += 25 * (sum(balance_scores) / len(balance_scores))

        # ── S2: Continuous lecture limit (25 pts) ──
        max_score += 25
        continuous_penalty = 0
        continuous_checks = 0
        for fid in faculty_daily_loads:
            for day in range(len(self.days)):
                consecutive = 0
                for slot in range(len(self.time_slots)):
                    if tracker.faculty_slots.get((fid, day, slot)):
                        consecutive += 1
                        if consecutive > 2:
                            continuous_penalty += 1
                    else:
                        consecutive = 0
                continuous_checks += 1
        if continuous_checks > 0:
            cont_score = max(0, 1.0 - continuous_penalty / max(1, continuous_checks) * 2)
            total_score += 25 * cont_score

        # ── S3: Class daily load balance (25 pts) ──
        max_score += 25
        class_daily_loads: Dict[int, List[int]] = {}
        for entry in schedule:
            if entry.class_id not in class_daily_loads:
                class_daily_loads[entry.class_id] = [0] * len(self.days)
            class_daily_loads[entry.class_id][entry.day] += 1

        if class_daily_loads:
            class_balance = []
            for cid, loads in class_daily_loads.items():
                variance = self._variance(loads)
                c_score = max(0, 1.0 - variance * 0.04)
                class_balance.append(c_score)
            total_score += 25 * (sum(class_balance) / len(class_balance))

        # ── S4: Subject spread across week (25 pts) ──
        max_score += 25
        subject_spread_scores = []
        for class_id, subjects in self.class_subject_map.items():
            for subject_id, hours in subjects:
                days_used = set()
                for entry in schedule:
                    if entry.class_id == class_id and entry.subject_id == subject_id:
                        days_used.add(entry.day)
                # More spread = better
                if hours > 0:
                    spread = len(days_used) / min(hours, len(self.days))
                    subject_spread_scores.append(min(1.0, spread))
        if subject_spread_scores:
            total_score += 25 * (sum(subject_spread_scores) / len(subject_spread_scores))

        # ── S5: Preferred day/period/session satisfaction (25 pts) ──
        max_score += 25
        preferred_match_score = 0.0
        preferred_total_count = 0
        
        for entry in schedule:
            pref = self.pref_map.get((entry.class_id, entry.subject_id, entry.faculty_id))
            if not pref:
                pref = self.pref_map.get((None, entry.subject_id, entry.faculty_id))
                
            if pref:
                pref_type, pref_day, pref_period = pref
                if pref_type != "none":
                    preferred_total_count += 1
                    matches = 0
                    total_pref_constraints = 0
                    
                    if pref_type == "morning":
                        total_pref_constraints += 1
                        if entry.time_slot < self.afternoon_threshold:
                            matches += 1
                        if pref_day is not None:
                            total_pref_constraints += 1
                            if entry.day == pref_day:
                                matches += 1
                    elif pref_type == "afternoon":
                        total_pref_constraints += 1
                        if entry.time_slot >= self.afternoon_threshold:
                            matches += 1
                        if pref_day is not None:
                            total_pref_constraints += 1
                            if entry.day == pref_day:
                                matches += 1
                    elif pref_type == "specific":
                        if pref_day is not None:
                            total_pref_constraints += 1
                            if entry.day == pref_day:
                                matches += 1
                        if pref_period is not None:
                            total_pref_constraints += 1
                            if entry.time_slot == pref_period:
                                matches += 1
                                
                    if total_pref_constraints > 0:
                        preferred_match_score += (matches / total_pref_constraints)
                        
        if preferred_total_count > 0:
            total_score += 25 * (preferred_match_score / preferred_total_count)
        else:
            total_score += 25

        # ── S6: Theory daily hours limit compliance (25 pts) ──
        max_score += 25
        theory_violations = 0
        theory_checks = 0
        
        class_subject_day_map: Dict[Tuple[int, int, int], int] = {}
        for entry in schedule:
            key = (entry.class_id, entry.subject_id, entry.day)
            class_subject_day_map[key] = class_subject_day_map.get(key, 0) + 1
            
        for (cid, sid, day), count in class_subject_day_map.items():
            sub = self.subjects.get(sid, {})
            is_theory = sub.get("subject_type") == "theory" if sub else False
            if is_theory:
                # Get dynamic hours_per_week for min_required_per_day
                hours_per_week = next((hrs for s_id, hrs in self.class_subject_map.get(cid, []) if s_id == sid), 3)
                num_days = max(1, len(self.days))
                min_required_per_day = (hours_per_week + num_days - 1) // num_days
                db_max_h = sub.get("hours_per_day", 2)
                max_h_day = 2 if (db_max_h == 7 or db_max_h is None or db_max_h <= 0) else db_max_h
                max_h_day = max(max_h_day, min_required_per_day)
                
                if count > max_h_day:
                    theory_violations += (count - max_h_day)
                theory_checks += 1
                
        if theory_checks > 0:
            theory_score = max(0.0, 1.0 - theory_violations / theory_checks)
            total_score += 25 * theory_score
        else:
            total_score += 25

        # Normalize score to be out of 100
        normalized_score = (total_score / max_score) * 100.0 if max_score > 0 else 0.0
        return round(normalized_score, 2)

    def _calculate_fitness(self, hard_violations: int, soft_score: float) -> float:
        """
        Calculate overall fitness score (0-100).
        Hard violations drastically reduce fitness.
        """
        if hard_violations > 0:
            # If there are hard violations, the timetable is invalid.
            # We return a very low score (<= 10.0) but keep a slight gradient for the solver.
            return max(0.0, 10.0 - hard_violations * 0.001)
        else:
            # No hard violations: fitness is between 50-100 based on soft score
            return 50 + soft_score * 0.5

    def _populate_violation_reasons(self, schedule: List[ScheduleEntry]):
        """Analyze the final schedule and attach violation reasons to entries."""
        # Reset all first
        for entry in schedule:
            entry.violation_reason = ""

        # 1. Class Overlap
        class_slots = {}
        for entry in schedule:
            key = (entry.class_id, entry.day, entry.time_slot)
            if key not in class_slots:
                class_slots[key] = []
            class_slots[key].append(entry)
        for key, entries in class_slots.items():
            if len(entries) > 1:
                for e in entries:
                    e.violation_reason = "Class Overlap"

        # 2. Faculty Overlap
        faculty_slots = {}
        for entry in schedule:
            key = (entry.faculty_id, entry.day, entry.time_slot)
            if key not in faculty_slots:
                faculty_slots[key] = []
            faculty_slots[key].append(entry)
        for key, entries in faculty_slots.items():
            if len(entries) > 1:
                first_sid = entries[0].subject_id
                if first_sid in self.common_subjects and all(e.subject_id == first_sid for e in entries):
                    pass
                else:
                    for e in entries:
                        e.violation_reason = "Faculty Overlap"

        # 3. Room Overlap
        room_slots = {}
        for entry in schedule:
            room = next((r for r in self.rooms if r["id"] == entry.room_id), None)
            room_name = room["name"] if room else str(entry.room_id)
            key = (room_name, entry.day, entry.time_slot)
            if key not in room_slots:
                room_slots[key] = []
            room_slots[key].append(entry)
        for key, entries in room_slots.items():
            if len(entries) > 1:
                first_sid = entries[0].subject_id
                if first_sid in self.common_subjects and all(e.subject_id == first_sid for e in entries):
                    pass
                else:
                    for e in entries:
                        e.violation_reason = "Room Overlap"

        # 4. Room Mismatch
        for entry in schedule:
            if entry.violation_reason:
                continue
            room = next((r for r in self.rooms if r["id"] == entry.room_id), None)
            if room:
                room_name = room["name"]
                same_named_rooms = [r for r in self.rooms if r["name"] == room_name]
                is_permitted = any(
                    self._is_room_class_permitted(r, {entry.class_id}) and
                    self._is_room_permitted_for_classes(r, {entry.class_id}, entry.subject_id)
                    for r in same_named_rooms
                )
                if not is_permitted:
                    entry.violation_reason = "Room Mismatch"

        # 5. Theory Daily Limit and Consecutiveness (C9)
        class_subject_day_slots = {}
        for entry in schedule:
            sub_info = self.subjects.get(entry.subject_id, {})
            is_theory = sub_info.get("subject_type", "").lower() == "theory"
            if is_theory:
                key = (entry.class_id, entry.subject_id, entry.day)
                if key not in class_subject_day_slots:
                    class_subject_day_slots[key] = []
                class_subject_day_slots[key].append(entry)

        for (cid, sid, day), entries in class_subject_day_slots.items():
            # Check 1: Max 2 hours total
            if len(entries) > 2:
                for e in entries:
                    e.violation_reason = "Theory Cap Exceeded"
                continue

            # Check 2: Max 2 consecutive
            if len(entries) > 1:
                entries.sort(key=lambda x: x.time_slot)
                consecutive = 1
                max_consecutive = 1
                for i in range(1, len(entries)):
                    if entries[i].time_slot == entries[i-1].time_slot + 1:
                        consecutive += 1
                        if consecutive > max_consecutive:
                            max_consecutive = consecutive
                    else:
                        consecutive = 1
                if max_consecutive > 2:
                    for e in entries:
                        e.violation_reason = "Theory Consecutive Limit Exceeded"

        # 6. Lab boundary / consecutiveness
        class_subject_day_entries = {}
        for entry in schedule:
            subject_info = self.subjects.get(entry.subject_id, {})
            if subject_info.get("subject_type") in ("lab", "project"):
                key = (entry.class_id, entry.subject_id, entry.day)
                if key not in class_subject_day_entries:
                    class_subject_day_entries[key] = []
                class_subject_day_entries[key].append(entry)
        for (cid, sid, day), entries in class_subject_day_entries.items():
            entries.sort(key=lambda x: x.time_slot)
            slots = [e.time_slot for e in entries]
            is_consecutive = True
            for idx in range(1, len(slots)):
                if slots[idx] != slots[0] + idx:
                    is_consecutive = False
                    break
            if not is_consecutive:
                for e in entries:
                    e.violation_reason = "Lab Not Consecutive"
                continue
            min_slot = min(slots)
            block_size = len(slots)
            if self._is_block_crossing_breaks(min_slot, block_size):
                for e in entries:
                    e.violation_reason = "Lab Spans Break"

        # 7. Placeholder Ceiling (C8)
        class_subject_totals = {}
        for entry in schedule:
            key = (entry.class_id, entry.subject_id)
            class_subject_totals[key] = class_subject_totals.get(key, 0) + 1

        for class_id, subjects in self.class_subject_map.items():
            placeholders = []
            lab_hours = 0
            known_theory_hours = 0
            
            for subject_id, resolved_hours in subjects:
                sub_info = self.subjects.get(subject_id, {})
                is_lab = sub_info.get("subject_type", "").lower() in ("lab", "project")
                if is_lab:
                    lab_hours += resolved_hours
                else:
                    is_placeholder = (
                        sub_info.get("hours_per_week") == 7 and 
                        sub_info.get("hours_per_day") == 7
                    )
                    if is_placeholder:
                        placeholders.append(subject_id)
                    else:
                        known_theory_hours += resolved_hours

            if placeholders:
                total_slots = len(self.days) * len(self.time_slots)
                remaining_slots = total_slots - (lab_hours + known_theory_hours)
                target = remaining_slots // len(placeholders)
                
                for subject_id in placeholders:
                    actual_hours = class_subject_totals.get((class_id, subject_id), 0)
                    if actual_hours > target + 1:
                        for entry in schedule:
                            if entry.class_id == class_id and entry.subject_id == subject_id:
                                entry.violation_reason = "Placeholder Ceiling Violated"

    @staticmethod
    def _variance(data: List[int]) -> float:
        """Calculate variance of a list of integers."""
        if not data:
            return 0.0
        mean = sum(data) / len(data)
        return sum((x - mean) ** 2 for x in data) / len(data)

    def _calculate_distribution_score(self, schedule: List[ScheduleEntry]) -> float:
        """
        Calculate distribution score (lower is better).
        Designed to minimize standard deviation/variance of daily frequencies for theory subjects.
        Also adds high penalty for theory subjects scheduled 3+ times on a single day when there are 0-count days.
        """
        import math
        total_score = 0.0
        
        for class_id, subjects in self.class_subject_map.items():
            for subject_id, hours in subjects:
                sub_info = self.subjects.get(subject_id, {})
                is_theory = sub_info.get("subject_type", "").lower() == "theory"
                if is_theory:
                    # Count daily occurrences
                    daily_counts = [0] * len(self.days)
                    for entry in schedule:
                        if entry.class_id == class_id and entry.subject_id == subject_id:
                            if 0 <= entry.day < len(daily_counts):
                                daily_counts[entry.day] += 1
                                
                    # Standard deviation calculation
                    mean = hours / len(self.days)
                    variance = sum((c - mean) ** 2 for c in daily_counts) / len(self.days)
                    std_dev = math.sqrt(variance)
                    total_score += std_dev * 10.0
                    
                    # Explicit Subject Spread Constraint penalty
                    has_three_or_more = any(c >= 3 for c in daily_counts)
                    has_zero = any(c == 0 for c in daily_counts)
                    if hours >= 3 and has_three_or_more and has_zero:
                        total_score += 1000.0  # Large penalty for extreme unbalance
                        
                    # Cap violation penalty (strictly max 2 hours of a theory subject per day)
                    for c in daily_counts:
                        if c > 2:
                            total_score += (c - 2) * 5000.0
                            
        return total_score

    def _run_smoothing_phase(self, schedule: List[ScheduleEntry], tracker: OccupancyTracker, start_time: float, target_time: float) -> Tuple[List[ScheduleEntry], OccupancyTracker]:
        """
        Pass 2: Smoothing Phase.
        Runs a local search/simulated annealing loop designed to minimize the standard deviation
        of daily frequencies for each theory subject and satisfy the spread constraints.
        """
        import math
        import copy
        import random
        
        current_schedule = copy.deepcopy(schedule)
        current_tracker = copy.deepcopy(tracker)
        
        best_sched = current_schedule
        best_track = current_tracker
        best_score = self._calculate_distribution_score(best_sched)
        best_hard = self._count_hard_violations(best_sched)

        temp = 10.0
        cooling_rate = 0.99
        
        while time.time() - start_time < target_time:
            temp *= cooling_rate
            if temp < 0.1:
                temp = 1.0  # reheat
                
            # Backup current state of schedule entries and tracker
            backup_entries = [(e, e.day, e.time_slot, e.room_id) for e in current_schedule]
            backup_tracker = copy.deepcopy(current_tracker)

            # Find candidates for smoothing (extreme unbalance or theory cap violations)
            unbalanced_candidates = []
            for class_id, subjects in self.class_subject_map.items():
                for subject_id, hours in subjects:
                    sub_info = self.subjects.get(subject_id, {})
                    is_theory = sub_info.get("subject_type", "").lower() == "theory"
                    if is_theory:
                        # Count daily entries
                        daily_counts = [0] * len(self.days)
                        for e in current_schedule:
                            if e.class_id == class_id and e.subject_id == subject_id:
                                if 0 <= e.day < len(daily_counts):
                                    daily_counts[e.day] += 1
                        
                        has_three_or_more = any(c >= 3 for c in daily_counts)
                        has_zero = any(c == 0 for c in daily_counts)
                        if (hours >= 3 and has_three_or_more and has_zero) or any(c > 2 for c in daily_counts):
                            unbalanced_candidates.append((class_id, subject_id, daily_counts))

            if not unbalanced_candidates:
                # Fallback: choose any theory subject with > 1 hours to smooth standard deviation
                for class_id, subjects in self.class_subject_map.items():
                    for subject_id, hours in subjects:
                        sub_info = self.subjects.get(subject_id, {})
                        is_theory = sub_info.get("subject_type", "").lower() == "theory"
                        if is_theory and hours > 1:
                            unbalanced_candidates.append((class_id, subject_id, None))

            if not unbalanced_candidates:
                break

            class_id, subject_id, daily_counts = random.choice(unbalanced_candidates)
            
            # Find scheduled entries for this class/subject
            sub_entries = [e for e in current_schedule if e.class_id == class_id and e.subject_id == subject_id]
            if not sub_entries:
                continue
                
            entry_to_move = random.choice(sub_entries)
            
            # Target day: day where count is 0, or just a random different day
            if daily_counts:
                zero_days = [d for d in range(len(self.days)) if daily_counts[d] == 0]
                target_day = random.choice(zero_days) if zero_days else random.randint(0, len(self.days) - 1)
            else:
                target_day = random.randint(0, len(self.days) - 1)
                
            if target_day == entry_to_move.day:
                continue

            target_slot = random.randint(0, len(self.time_slots) - 1)
            
            # Lock entry_to_move if it currently satisfies its specific preference but the target slot does not
            pref = self.pref_map.get((entry_to_move.class_id, entry_to_move.subject_id, entry_to_move.faculty_id))
            if not pref:
                pref = self.pref_map.get((None, entry_to_move.subject_id, entry_to_move.faculty_id))
            if pref:
                pref_type, pref_day, pref_period = pref
                if pref_type == "specific":
                    match_day = (pref_day is None or entry_to_move.day == pref_day)
                    match_period = (pref_period is None or entry_to_move.time_slot == pref_period)
                    if match_day and match_period:
                        target_match_day = (pref_day is None or target_day == pref_day)
                        target_match_slot = (pref_period is None or target_slot == pref_period)
                        if not (target_match_day and target_match_slot):
                            continue
            
            # Check preferences for entry_to_move
            pref = self.pref_map.get((entry_to_move.class_id, entry_to_move.subject_id, entry_to_move.faculty_id))
            if not pref:
                pref = self.pref_map.get((None, entry_to_move.subject_id, entry_to_move.faculty_id))
            if pref:
                pref_type, pref_day, pref_period = pref
                if pref_type == "specific":
                    if pref_day is not None and target_day != pref_day:
                        continue
                    if pref_period is not None and target_slot != pref_period:
                        continue

            # Find if there is an entry at the target slot for this class
            target_entry = next((e for e in current_schedule if e.class_id == class_id and e.day == target_day and e.time_slot == target_slot), None)
            
            if target_entry:
                t_pref = self.pref_map.get((target_entry.class_id, target_entry.subject_id, target_entry.faculty_id))
                if not t_pref:
                    t_pref = self.pref_map.get((None, target_entry.subject_id, target_entry.faculty_id))
                if t_pref:
                    t_pref_type, t_pref_day, t_pref_period = t_pref
                    if t_pref_type == "specific":
                        t_match_day = (t_pref_day is None or target_entry.day == t_pref_day)
                        t_match_period = (t_pref_period is None or target_entry.time_slot == t_pref_period)
                        if t_match_day and t_match_period:
                            new_match_day = (t_pref_day is None or entry_to_move.day == t_pref_day)
                            new_match_slot = (t_pref_period is None or entry_to_move.time_slot == t_pref_period)
                            if not (new_match_day and new_match_slot):
                                continue
            
            # Perform Move/Swap
            success = False
            if target_entry:
                # Check preferences for target_entry
                t_pref = self.pref_map.get((target_entry.class_id, target_entry.subject_id, target_entry.faculty_id))
                if not t_pref:
                    t_pref = self.pref_map.get((None, target_entry.subject_id, target_entry.faculty_id))
                if t_pref:
                    t_pref_type, t_pref_day, t_pref_period = t_pref
                    if t_pref_type == "specific":
                        if t_pref_day is not None and entry_to_move.day != t_pref_day:
                            continue
                        if t_pref_period is not None and entry_to_move.time_slot != t_pref_period:
                            continue

                # Swap only if both are theory subjects and not common subjects
                t_sub_info = self.subjects.get(target_entry.subject_id, {})
                if t_sub_info.get("subject_type", "").lower() == "theory":
                    if entry_to_move.subject_id not in self.common_subjects and target_entry.subject_id not in self.common_subjects:
                        # Release both
                        current_tracker.release(entry_to_move.faculty_id, entry_to_move.room_id, entry_to_move.class_id, entry_to_move.subject_id, entry_to_move.day, entry_to_move.time_slot)
                        current_tracker.release(target_entry.faculty_id, target_entry.room_id, target_entry.class_id, target_entry.subject_id, target_entry.day, target_entry.time_slot)
                        
                        # Find eligible rooms
                        rooms1 = self._get_eligible_rooms({class_id}, entry_to_move.subject_id, is_lab=False)
                        rooms2 = self._get_eligible_rooms({class_id}, target_entry.subject_id, is_lab=False)
                        r1 = rooms1[0]["id"] if rooms1 else entry_to_move.room_id
                        r2 = rooms2[0]["id"] if rooms2 else target_entry.room_id
                        
                        # Swap values
                        old_day, old_slot = entry_to_move.day, entry_to_move.time_slot
                        entry_to_move.day, entry_to_move.time_slot, entry_to_move.room_id = target_day, target_slot, r1
                        target_entry.day, target_entry.time_slot, target_entry.room_id = old_day, old_slot, r2
                        
                        # Check occupancy
                        if (current_tracker.is_available(entry_to_move.faculty_id, entry_to_move.room_id, entry_to_move.class_id, entry_to_move.day, entry_to_move.time_slot, entry_to_move.subject_id) and
                            current_tracker.is_available(target_entry.faculty_id, target_entry.room_id, target_entry.class_id, target_entry.day, target_entry.time_slot, target_entry.subject_id)):
                            
                            current_tracker.occupy(entry_to_move.faculty_id, entry_to_move.room_id, entry_to_move.class_id, entry_to_move.subject_id, entry_to_move.day, entry_to_move.time_slot)
                            current_tracker.occupy(target_entry.faculty_id, target_entry.room_id, target_entry.class_id, target_entry.subject_id, target_entry.day, target_entry.time_slot)
                            success = True
            else:
                # Simple Move to empty slot
                current_tracker.release(entry_to_move.faculty_id, entry_to_move.room_id, entry_to_move.class_id, entry_to_move.subject_id, entry_to_move.day, entry_to_move.time_slot)
                
                rooms = self._get_eligible_rooms({class_id}, entry_to_move.subject_id, is_lab=False)
                r = rooms[0]["id"] if rooms else entry_to_move.room_id
                
                entry_to_move.day, entry_to_move.time_slot, entry_to_move.room_id = target_day, target_slot, r
                
                if current_tracker.is_available(entry_to_move.faculty_id, entry_to_move.room_id, entry_to_move.class_id, entry_to_move.day, entry_to_move.time_slot, entry_to_move.subject_id):
                    current_tracker.occupy(entry_to_move.faculty_id, entry_to_move.room_id, entry_to_move.class_id, entry_to_move.subject_id, entry_to_move.day, entry_to_move.time_slot)
                    success = True

            if success:
                new_hard = self._count_hard_violations(current_schedule)
                new_score = self._calculate_distribution_score(current_schedule)
                
                score_diff = new_score - best_score
                accept = False
                if new_hard <= best_hard:
                    if score_diff < 0:
                        accept = True
                    else:
                        p = math.exp(-score_diff / temp)
                        if random.random() < p:
                            accept = True
                            
                if accept:
                    best_score = new_score
                    best_hard = new_hard
                    best_sched = copy.deepcopy(current_schedule)
                    best_track = copy.deepcopy(current_tracker)
                else:
                    # Revert entries & tracker
                    for e, d, s, r in backup_entries:
                        e.day, e.time_slot, e.room_id = d, s, r
                    current_tracker = backup_tracker
            else:
                # Revert entries & tracker
                for e, d, s, r in backup_entries:
                    e.day, e.time_slot, e.room_id = d, s, r
                current_tracker = backup_tracker
                
        return best_sched, best_track

    def _resolve_theory_cap_violations(self, schedule: List[ScheduleEntry], tracker: OccupancyTracker) -> Tuple[List[ScheduleEntry], OccupancyTracker]:
        """
        Specifically targets theory subjects scheduled 3+ times on any day for any class.
        Swaps the excess hour to a different day that has 0 or 1 hour of that subject,
        ensuring no faculty or room clashes are created.
        """
        import copy
        import random

        current_schedule = copy.deepcopy(schedule)
        current_tracker = copy.deepcopy(tracker)

        max_attempts = 1000
        attempt = 0

        while attempt < max_attempts:
            attempt += 1
            # 1. Identify all violations
            violations = []
            for class_id, subjects in self.class_subject_map.items():
                for subject_id, _ in subjects:
                    sub_info = self.subjects.get(subject_id, {})
                    is_theory = sub_info.get("subject_type", "").lower() == "theory"
                    if is_theory and subject_id not in self.common_subjects:
                        daily_counts = [0] * len(self.days)
                        for e in current_schedule:
                            if e.class_id == class_id and e.subject_id == subject_id:
                                if 0 <= e.day < len(daily_counts):
                                    daily_counts[e.day] += 1
                        
                        for d, count in enumerate(daily_counts):
                            if count >= 3:
                                violations.append((class_id, subject_id, d, daily_counts))

            if not violations:
                break  # No violations left!

            # Choose a violation
            class_id, subject_id, day_from, daily_counts = random.choice(violations)

            # Find entries for this class, subject, day_from
            entries_from = [e for e in current_schedule if e.class_id == class_id and e.subject_id == subject_id and e.day == day_from]
            if not entries_from:
                continue
            entry_to_move = random.choice(entries_from)

            # Find a target day_to that has 0 or 1 hour of this subject
            candidate_days = [d for d in range(len(self.days)) if d != day_from and daily_counts[d] <= 1]
            if not candidate_days:
                continue
            random.shuffle(candidate_days)

            swapped = False
            for day_to in candidate_days:
                # Find all theory entries for this class on day_to
                entries_to = [
                    e for e in current_schedule
                    if e.class_id == class_id and e.day == day_to and
                    self.subjects.get(e.subject_id, {}).get("subject_type", "").lower() == "theory" and
                    e.subject_id != subject_id and
                    e.subject_id not in self.common_subjects
                ]
                if not entries_to:
                    continue
                random.shuffle(entries_to)

                for target_entry in entries_to:
                    t_sub_id = target_entry.subject_id
                    t_counts = [0] * len(self.days)
                    for e in current_schedule:
                        if e.class_id == class_id and e.subject_id == t_sub_id:
                            if 0 <= e.day < len(t_counts):
                                t_counts[e.day] += 1
                    
                    if t_counts[day_from] >= 2:
                        continue # Target subject would exceed daily cap on day_from

                    # Temporary backup of the tracker
                    backup_tracker = copy.deepcopy(current_tracker)

                    # Release both
                    current_tracker.release(entry_to_move.faculty_id, entry_to_move.room_id, class_id, subject_id, entry_to_move.day, entry_to_move.time_slot)
                    current_tracker.release(target_entry.faculty_id, target_entry.room_id, class_id, t_sub_id, target_entry.day, target_entry.time_slot)

                    # Check room eligibility
                    rooms1 = self._get_eligible_rooms({class_id}, subject_id, is_lab=False)
                    rooms2 = self._get_eligible_rooms({class_id}, t_sub_id, is_lab=False)
                    r1 = rooms1[0]["id"] if rooms1 else entry_to_move.room_id
                    r2 = rooms2[0]["id"] if rooms2 else target_entry.room_id

                    # Tentative swap values
                    old_day, old_slot = entry_to_move.day, entry_to_move.time_slot
                    target_day, target_slot = target_entry.day, target_entry.time_slot

                    # Lock entry_to_move if currently satisfying but swap doesn't
                    pref = self.pref_map.get((entry_to_move.class_id, entry_to_move.subject_id, entry_to_move.faculty_id))
                    if not pref:
                        pref = self.pref_map.get((None, entry_to_move.subject_id, entry_to_move.faculty_id))
                    if pref:
                        pref_type, pref_day, pref_period = pref
                        if pref_type == "specific":
                            match_day = (pref_day is None or entry_to_move.day == pref_day)
                            match_period = (pref_period is None or entry_to_move.time_slot == pref_period)
                            if match_day and match_period:
                                target_match_day = (pref_day is None or target_day == pref_day)
                                target_match_slot = (pref_period is None or target_slot == pref_period)
                                if not (target_match_day and target_match_slot):
                                    continue
                                    
                    # Lock target_entry if currently satisfying but swap doesn't
                    t_pref = self.pref_map.get((target_entry.class_id, target_entry.subject_id, target_entry.faculty_id))
                    if not t_pref:
                        t_pref = self.pref_map.get((None, target_entry.subject_id, target_entry.faculty_id))
                    if t_pref:
                        t_pref_type, t_pref_day, t_pref_period = t_pref
                        if t_pref_type == "specific":
                            t_match_day = (t_pref_day is None or target_entry.day == t_pref_day)
                            t_match_period = (t_pref_period is None or target_entry.time_slot == t_pref_period)
                            if t_match_day and t_match_period:
                                new_match_day = (t_pref_day is None or old_day == t_pref_day)
                                new_match_slot = (t_pref_period is None or old_slot == t_pref_period)
                                if not (new_match_day and new_match_slot):
                                    continue

                    # Check availability (faculty, class, room)
                    if (current_tracker.is_available(entry_to_move.faculty_id, r1, class_id, target_day, target_slot, subject_id) and
                        current_tracker.is_available(target_entry.faculty_id, r2, class_id, old_day, old_slot, t_sub_id)):
                        
                        # Apply swap in tracker
                        current_tracker.occupy(entry_to_move.faculty_id, r1, class_id, subject_id, target_day, target_slot)
                        current_tracker.occupy(target_entry.faculty_id, r2, class_id, t_sub_id, old_day, old_slot)

                        # Update entries
                        entry_to_move.day, entry_to_move.time_slot, entry_to_move.room_id = target_day, target_slot, r1
                        target_entry.day, target_entry.time_slot, target_entry.room_id = old_day, old_slot, r2

                        # Verify we didn't introduce hard violations
                        new_hard = self._count_hard_violations(current_schedule)
                        if new_hard > self._count_hard_violations(schedule):
                            # Revert values
                            entry_to_move.day, entry_to_move.time_slot, entry_to_move.room_id = old_day, old_slot, entry_to_move.room_id
                            target_entry.day, target_entry.time_slot, target_entry.room_id = target_day, target_slot, target_entry.room_id
                            current_tracker = backup_tracker
                        else:
                            swapped = True
                            break
                    else:
                        # Revert tracker
                        current_tracker = backup_tracker

                if swapped:
                    break

            if not swapped:
                # Simple Move to empty slot
                for day_to in candidate_days:
                    for slot_to in range(len(self.time_slots)):
                        if current_tracker.class_slots.get((class_id, day_to, slot_to)) is None:
                            backup_tracker = copy.deepcopy(current_tracker)
                            current_tracker.release(entry_to_move.faculty_id, entry_to_move.room_id, class_id, subject_id, entry_to_move.day, entry_to_move.time_slot)
                            
                            rooms = self._get_eligible_rooms({class_id}, subject_id, is_lab=False)
                            r = rooms[0]["id"] if rooms else entry_to_move.room_id
                            
                            if current_tracker.is_available(entry_to_move.faculty_id, r, class_id, day_to, slot_to, subject_id):
                                current_tracker.occupy(entry_to_move.faculty_id, r, class_id, subject_id, day_to, slot_to)
                                old_day, old_slot = entry_to_move.day, entry_to_move.time_slot
                                entry_to_move.day, entry_to_move.time_slot, entry_to_move.room_id = day_to, slot_to, r
                                
                                new_hard = self._count_hard_violations(current_schedule)
                                if new_hard > self._count_hard_violations(schedule):
                                    entry_to_move.day, entry_to_move.time_slot, entry_to_move.room_id = old_day, old_slot, entry_to_move.room_id
                                    current_tracker = backup_tracker
                                else:
                                    swapped = True
                                    break
                            else:
                                current_tracker = backup_tracker
                    if swapped:
                        break

        return current_schedule, current_tracker

    def _pre_validate_schedule(self, schedule: List[ScheduleEntry]) -> bool:
        """
        Run background check pass. If a theory cap is violated or an extreme unbalance is detected,
        return False to reject the schedule.
        """
        for class_id, subjects in self.class_subject_map.items():
            for subject_id, hours in subjects:
                sub_info = self.subjects.get(subject_id, {})
                is_theory = sub_info.get("subject_type", "").lower() == "theory"
                if is_theory:
                    daily_counts = [0] * len(self.days)
                    for entry in schedule:
                        if entry.class_id == class_id and entry.subject_id == subject_id:
                            if 0 <= entry.day < len(daily_counts):
                                daily_counts[entry.day] += 1
                                
                    # 1. Theory cap: max 2 periods per day
                    if any(c > 2 for c in daily_counts):
                        return False
                        
                    # 2. Extreme unbalance: hours >= 3, appears 3+ times on a single day, and 0 times on another day
                    has_three_or_more = any(c >= 3 for c in daily_counts)
                    has_zero = any(c == 0 for c in daily_counts)
                    if hours >= 3 and has_three_or_more and has_zero:
                        return False
                        
        return True

    def _is_any_pref_slot_breached(self, schedule: List[ScheduleEntry]) -> bool:
        """
        Check if ANY faculty preferred slot or day condition is breached.
        """
        for entry in schedule:
            pref = self.pref_map.get((entry.class_id, entry.subject_id, entry.faculty_id))
            if not pref:
                pref = self.pref_map.get((None, entry.subject_id, entry.faculty_id))
            if pref:
                pref_type, pref_day, pref_period = pref
                if pref_type == "specific":
                    if pref_period is not None and entry.time_slot != pref_period:
                        return True
                    if pref_day is not None and entry.day != pref_day:
                        return True
        return False


# ═══════════════════════════════════════════════════════════
#  CONFLICT DETECTION (for post-generation analysis)
# ═══════════════════════════════════════════════════════════

def detect_conflicts(
    schedule: List[dict],
    days: List[str] = DAYS,
    time_slots: List[str] = TIME_SLOTS,
    faculty_subjects: List[dict] = None,
    subjects: List[dict] = None,
    class_subjects: List[dict] = None,
    rooms: List[dict] = None,
    classes: List[dict] = None,
) -> List[dict]:
    """
    Analyze a generated schedule and return list of conflicts.
    Each conflict contains: type, severity, description, entries involved.
    """
    conflicts = []

    # Check Room Type and Class/Subject Restrictions
    if rooms is not None:
        rooms_map = {
            r["id"]: {
                "id": r["id"],
                "name": r["name"],
                "is_lab": r.get("is_lab", False),
                "assigned_classes": r.get("assigned_classes"),
                "belongs_to_class_id": r.get("belongs_to_class_id"),
                "associated_subject_id": r.get("associated_subject_id"),
            }
            for r in rooms
        }
        classes_map = {c["id"]: c["name"] for c in (classes or [])}
    else:
        try:
            from .database import SessionLocal
            from .models import Room, ClassSection
            db = SessionLocal()
            db_rooms = db.query(Room).all()
            db_classes = db.query(ClassSection).all()
            rooms_map = {r.id: {
                "id": r.id,
                "name": r.name,
                "is_lab": r.is_lab,
                "assigned_classes": r.assigned_classes,
                "belongs_to_class_id": r.belongs_to_class_id,
                "associated_subject_id": r.associated_subject_id
            } for r in db_rooms}
            classes_map = {c.id: c.name for c in db_classes}
            db.close()
        except Exception:
            rooms_map = {}
            classes_map = {}

    if subjects:
        subjects_map = {s["id"]: s for s in subjects}
        # Pre-group rooms by name for multi-row shared room matching
        rooms_by_name = {}
        for r in rooms_map.values():
            name = r["name"]
            if name not in rooms_by_name:
                rooms_by_name[name] = []
            rooms_by_name[name].append(r)

        for entry in schedule:
            room = rooms_map.get(entry["room_id"])
            if room:
                sub = subjects_map.get(entry["subject_id"])
                if sub:
                    same_named_rooms = rooms_by_name.get(room["name"], [room])
                    is_lab = sub.get("subject_type") in ("lab", "project")

                    # Helper to check if a specific room dict permits this assignment
                    def check_room_permitted(r: dict) -> bool:
                        if is_lab != r["is_lab"]:
                            return False
                        assigned_classes_str = r.get("assigned_classes")
                        if assigned_classes_str:
                            try:
                                assigned_ids = [int(x.strip()) for x in str(assigned_classes_str).split(",") if x.strip().isdigit()]
                                if assigned_ids and entry["class_id"] not in assigned_ids:
                                    return False
                            except Exception:
                                pass
                        belongs_class = r.get("belongs_to_class_id")
                        if belongs_class is not None and entry["class_id"] != belongs_class:
                            return False
                        assoc_sub = r.get("associated_subject_id")
                        if assoc_sub is not None and entry["subject_id"] != assoc_sub:
                            return False
                        return True

                    any_permitted = any(check_room_permitted(r) for r in same_named_rooms)

                    if not any_permitted:
                        has_correct_type = any(is_lab == r["is_lab"] for r in same_named_rooms)

                        def check_class_permitted(r: dict) -> bool:
                            assigned_classes_str = r.get("assigned_classes")
                            if assigned_classes_str:
                                try:
                                    assigned_ids = [int(x.strip()) for x in str(assigned_classes_str).split(",") if x.strip().isdigit()]
                                    if assigned_ids and entry["class_id"] not in assigned_ids:
                                        return False
                                except Exception:
                                    pass
                            belongs_class = r.get("belongs_to_class_id")
                            if belongs_class is not None and entry["class_id"] != belongs_class:
                                return False
                            return True

                        has_class_permission = any(check_class_permitted(r) for r in same_named_rooms)

                        if not has_correct_type:
                            if is_lab:
                                conflicts.append({
                                    "type": "Room Type Mismatch",
                                    "severity": "high",
                                    "description": f"Lab subject '{sub.get('name')}' is assigned to theory room '{room['name']}'.",
                                    "entries": [entry]
                                })
                            else:
                                conflicts.append({
                                    "type": "Room Type Mismatch",
                                    "severity": "high",
                                    "description": f"Theory subject '{sub.get('name')}' is assigned to lab room '{room['name']}'.",
                                    "entries": [entry]
                                })
                        elif not has_class_permission:
                            assigned_classes_str = room.get("assigned_classes")
                            belongs_class = room.get("belongs_to_class_id")
                            class_name = classes_map.get(entry["class_id"], f"Class {entry['class_id']}")
                            if belongs_class is not None:
                                expected_class_name = classes_map.get(belongs_class, f"Class {belongs_class}")
                                conflicts.append({
                                    "type": "Room Restriction Violation",
                                    "severity": "high",
                                    "description": f"Room '{room['name']}' is owned by '{expected_class_name}', but is assigned to '{class_name}'.",
                                    "entries": [entry]
                                })
                            else:
                                conflicts.append({
                                    "type": "Room Restriction Violation",
                                    "severity": "high",
                                    "description": f"Room '{room['name']}' is restricted to class sections: {assigned_classes_str}, but is assigned to '{class_name}'.",
                                    "entries": [entry]
                                })
                        else:
                            sub_name = sub.get('name') if sub else f"Subject {entry['subject_id']}"
                            conflicts.append({
                                "type": "Room Subject Restriction Violation",
                                "severity": "high",
                                "description": f"Room '{room['name']}' is restricted to a different subject, but is assigned to '{sub_name}'.",
                                "entries": [entry]
                            })

    # Check Lab Consecutiveness and Session Boundary
    if subjects:
        subjects_map = {s["id"]: s for s in subjects}
        class_subject_day_entries = {}
        for entry in schedule:
            sub = subjects_map.get(entry["subject_id"])
            if sub and sub.get("subject_type") in ("lab", "project"):
                key = (entry["class_id"], entry["subject_id"], entry["day"])
                if key not in class_subject_day_entries:
                    class_subject_day_entries[key] = []
                class_subject_day_entries[key].append(entry)
                
        # Import CONFIG_PARAMS locally
        try:
            from .config import CONFIG_PARAMS as cfg
            lunch_after = cfg.get("lunch_after", 4)
        except Exception:
            lunch_after = 4
            
        for (cid, sid, day), entries in class_subject_day_entries.items():
            sub = subjects_map.get(sid)
            day_name = days[day] if day < len(days) else f"Day {day}"
            sub_name = sub.get("name", f"Subject {sid}")
            sub_code = sub.get("code", "")
            
            entries.sort(key=lambda x: x["time_slot"])
            slots = [e["time_slot"] for e in entries]
            
            is_consecutive = True
            for idx in range(1, len(slots)):
                if slots[idx] != slots[0] + idx:
                    is_consecutive = False
                    break
                    
            if not is_consecutive:
                conflicts.append({
                    "type": "Lab Consecutiveness Violation",
                    "severity": "high",
                    "description": f"Lab subject '{sub_name}' ({sub_code}) has split periods on {day_name} (slots: {', '.join(time_slots[s] if s < len(time_slots) else f'Slot {s}' for s in slots)}). All lab periods must be consecutive.",
                    "entries": entries,
                })
                
            # Check if lab spans across lunch or short breaks
            min_slot = min(slots)
            block_size = len(slots)
            has_break_violation = False
            violation_description = ""
            
            breaks = []
            if lunch_after > 0:
                breaks.append((lunch_after, "lunch break"))
                
            try:
                from .config import CONFIG_PARAMS as cfg
                short_break_after = cfg.get("short_break_after", 0)
                short_break_2_after = cfg.get("short_break_2_after", 0)
            except Exception:
                short_break_after = 0
                short_break_2_after = 0
                
            if short_break_after > 0:
                breaks.append((short_break_after, "short break"))
            if short_break_2_after > 0:
                breaks.append((short_break_2_after, "short break 2"))
                
            for k, break_name in breaks:
                if min_slot <= k - 1 < min_slot + block_size - 1:
                    has_break_violation = True
                    violation_description = f"Lab subject '{sub_name}' ({sub_code}) spans across the {break_name} on {day_name}. It must be scheduled entirely in one session without crossing breaks."
                    break
                    
            if has_break_violation:
                conflicts.append({
                    "type": "Lab Session Boundary Violation",
                    "severity": "high",
                    "description": violation_description,
                    "entries": entries,
                })

    # Check Theory consecutive periods and daily limits
    if subjects:
        subjects_map = {s["id"]: s for s in subjects}
        theory_subject_day_entries = {}
        for entry in schedule:
            sub = subjects_map.get(entry["subject_id"])
            if sub and sub.get("subject_type", "").lower() == "theory":
                key = (entry["class_id"], entry["subject_id"], entry["day"])
                if key not in theory_subject_day_entries:
                    theory_subject_day_entries[key] = []
                theory_subject_day_entries[key].append(entry)

        for (cid, sid, day), entries in theory_subject_day_entries.items():
            sub = subjects_map.get(sid)
            day_name = days[day] if day < len(days) else f"Day {day}"
            sub_name = sub.get("name", f"Subject {sid}")
            sub_code = sub.get("code", "")

            # Check 1: Max 2 hours per day
            if len(entries) > 2:
                conflicts.append({
                    "type": "Theory Daily Limit Violation",
                    "severity": "high",
                    "description": f"Theory subject '{sub_name}' ({sub_code}) has {len(entries)} periods scheduled on {day_name}, but it is strictly capped at a maximum of 2 periods per day.",
                    "entries": entries,
                })

            # Check 2: Max 2 consecutive periods
            if len(entries) > 1:
                entries.sort(key=lambda x: x["time_slot"])
                slots = [e["time_slot"] for e in entries]
                consecutive = 1
                max_consecutive = 1
                for idx in range(1, len(slots)):
                    if slots[idx] == slots[idx-1] + 1:
                        consecutive += 1
                        if consecutive > max_consecutive:
                            max_consecutive = consecutive
                    else:
                        consecutive = 1
                if max_consecutive > 2:
                    conflicts.append({
                        "type": "Theory Consecutiveness Violation",
                        "severity": "high",
                        "description": f"Theory subject '{sub_name}' ({sub_code}) has {max_consecutive} consecutive periods scheduled on {day_name}, but theory courses are strictly capped at a maximum of 2 consecutive periods.",
                        "entries": entries,
                    })

    faculty_slots = {}
    room_slots = {}
    class_slots = {}

    # Check Subject Daily Limits if subjects are provided
    if subjects:
        subjects_map = {s["id"]: s for s in subjects}
        class_subject_req_hours = {}
        if class_subjects:
            for cs in class_subjects:
                class_subject_req_hours[(cs["class_id"], cs["subject_id"])] = cs.get("hours_per_week")
        
        # Check Weekly Hours limit for Lab subjects
        class_subject_totals = {}
        class_subject_entries = {}
        for entry in schedule:
            key = (entry["class_id"], entry["subject_id"])
            class_subject_totals[key] = class_subject_totals.get(key, 0) + 1
            if key not in class_subject_entries:
                class_subject_entries[key] = []
            class_subject_entries[key].append(entry)
            
        for (cid, sid), count in class_subject_totals.items():
            sub = subjects_map.get(sid)
            if sub:
                is_lab_sub = sub.get("subject_type") in ("lab", "project")
                is_strict_theory = sub.get("subject_type") == "theory" and sub.get("hours_per_week") != 7
                if is_lab_sub or is_strict_theory:
                    req_hours = class_subject_req_hours.get((cid, sid))
                    if req_hours is None:
                        req_hours = sub.get("hours_per_week", 0)
                    if count != req_hours:
                        sub_name = sub.get("name", f"Subject {sid}")
                        sub_code = sub.get("code", "")
                        v_type = "Lab Weekly Hours Violation" if is_lab_sub else "Theory Weekly Hours Violation"
                        sub_type_str = "Lab" if is_lab_sub else "Theory"
                        conflicts.append({
                            "type": v_type,
                            "severity": "high",
                            "description": f"{sub_type_str} subject '{sub_name}' ({sub_code}) has {count} weekly hours scheduled, but it requires exactly {req_hours} hours.",
                            "entries": class_subject_entries[(cid, sid)],
                        })

        class_subject_day_counts = {}  # (class_id, subject_id, day) -> list of entries
        for entry in schedule:
            key = (entry["class_id"], entry["subject_id"], entry["day"])
            if key not in class_subject_day_counts:
                class_subject_day_counts[key] = []
            class_subject_day_counts[key].append(entry)
            
        for (cid, sid, day), entries in class_subject_day_counts.items():
            sub = subjects_map.get(sid)
            if sub:
                is_lab_sub = sub.get("subject_type") in ("lab", "project")
                num_days = max(1, len(days))
                
                if is_lab_sub:
                    hours_per_week = class_subject_req_hours.get((cid, sid))
                    if hours_per_week is None:
                        hours_per_week = sub.get("hours_per_week", 3)
                    min_required_per_day = (hours_per_week + num_days - 1) // num_days
                    max_h = sub.get("hours_per_day") if sub.get("hours_per_day") is not None and sub.get("hours_per_day") > 0 else 2
                    max_h = max(max_h, min_required_per_day)
                else:
                    # Try to get hours per week from ClassSubject first, fallback to actual scheduled counts
                    hours_per_week = class_subject_req_hours.get((cid, sid))
                    is_placeholder = (
                        sub.get("hours_per_week") == 7 and 
                        sub.get("hours_per_day") == 7
                    )
                    if hours_per_week is None or is_placeholder:
                        hours_per_week = class_subject_totals.get((cid, sid), 3)
                    min_required_per_day = (hours_per_week + num_days - 1) // num_days
                    db_max_h = sub.get("hours_per_day", 2)
                    max_h = 2 if (db_max_h == 7 or db_max_h is None or db_max_h <= 0) else db_max_h
                    max_h = max(max_h, min_required_per_day)
                
                day_name = days[day] if day < len(days) else f"Day {day}"
                sub_name = sub.get("name", f"Subject {sid}")
                sub_code = sub.get("code", "")
                
                if is_lab_sub:
                    if len(entries) != max_h:
                        conflicts.append({
                            "type": "Lab Block Allocation Violation",
                            "severity": "high",
                            "description": f"Lab subject '{sub_name}' ({sub_code}) has {len(entries)} periods scheduled on {day_name}, but its strict daily block allocation is {max_h} periods.",
                            "entries": entries,
                        })
                else:
                    if len(entries) > max_h:
                        conflicts.append({
                            "type": "Subject Daily Limit Exceeded",
                            "severity": "high",
                            "description": f"Subject '{sub_name}' ({sub_code}) is scheduled {len(entries)} times on {day_name}, which exceeds its daily limit of {max_h}.",
                            "entries": entries,
                        })

    # Build common subjects set if subjects are provided
    common_subjects = set()
    if subjects:
        common_subjects = {s["id"] for s in subjects if s.get("is_common")}

    # Validate common subjects synchronization across classes
    if subjects:
        class_common_entries = {}
        for entry in schedule:
            sid = entry["subject_id"]
            if sid in common_subjects:
                cid = entry["class_id"]
                if cid not in class_common_entries:
                    class_common_entries[cid] = {}
                if sid not in class_common_entries[cid]:
                    class_common_entries[cid][sid] = []
                class_common_entries[cid][sid].append(entry)

        common_slots_by_hour = {}
        for cid, subjects_dict in class_common_entries.items():
            for sid, entries in subjects_dict.items():
                entries.sort(key=lambda x: (x["day"], x["time_slot"]))
                for hour_idx, entry in enumerate(entries):
                    key = (sid, hour_idx)
                    if key not in common_slots_by_hour:
                        common_slots_by_hour[key] = []
                    common_slots_by_hour[key].append(entry)

        for (sid, hour_idx), entries in common_slots_by_hour.items():
            sub = subjects_map.get(sid, {})
            sub_name = sub.get("name", f"Subject {sid}")
            sub_code = sub.get("code", "")
            first = entries[0]
            for entry in entries[1:]:
                if entry["day"] != first["day"] or entry["time_slot"] != first["time_slot"]:
                    conflicts.append({
                        "type": "Common Subject Synchronization Violation",
                        "severity": "high",
                        "description": f"Common subject '{sub_name}' ({sub_code}) is not scheduled at the same time across all sections (hour {hour_idx+1}).",
                        "entries": entries,
                    })
                    break

    for entry in schedule:
        fkey = (entry["faculty_id"], entry["day"], entry["time_slot"])
        # Map room_id to name for double-booking conflict check
        room_obj = rooms_map.get(entry["room_id"])
        room_name = room_obj["name"] if room_obj else str(entry["room_id"])
        rkey = (room_name, entry["day"], entry["time_slot"])
        ckey = (entry["class_id"], entry["day"], entry["time_slot"])

        # Check faculty conflict
        if fkey in faculty_slots:
            existing = faculty_slots[fkey]
            if entry["subject_id"] in common_subjects and existing["subject_id"] == entry["subject_id"]:
                # Shared common subject: no overlap conflict
                pass
            else:
                day_name = days[entry['day']] if entry['day'] < len(days) else f"Day {entry['day']}"
                slot_name = time_slots[entry['time_slot']] if entry['time_slot'] < len(time_slots) else f"Slot {entry['time_slot']}"
                conflicts.append({
                    "type": "Faculty Overlap",
                    "severity": "high",
                    "description": f"Faculty is assigned to two classes at the same time on {day_name} at {slot_name}",
                    "entries": [existing, entry],
                })
        else:
            faculty_slots[fkey] = entry

        # Check room conflict
        if rkey in room_slots:
            existing = room_slots[rkey]
            if entry["subject_id"] in common_subjects and existing["subject_id"] == entry["subject_id"]:
                # Shared common subject room: no double-booking conflict
                pass
            else:
                day_name = days[entry['day']] if entry['day'] < len(days) else f"Day {entry['day']}"
                slot_name = time_slots[entry['time_slot']] if entry['time_slot'] < len(time_slots) else f"Slot {entry['time_slot']}"
                conflicts.append({
                    "type": "Room Double-Booking",
                    "severity": "high",
                    "description": f"Room is double-booked on {day_name} at {slot_name}",
                    "entries": [existing, entry],
                })
        else:
            room_slots[rkey] = entry

        # Check class conflict
        if ckey in class_slots:
            day_name = days[entry['day']] if entry['day'] < len(days) else f"Day {entry['day']}"
            slot_name = time_slots[entry['time_slot']] if entry['time_slot'] < len(time_slots) else f"Slot {entry['time_slot']}"
            conflicts.append({
                "type": "Class Overlap",
                "severity": "high",
                "description": f"Class has two subjects at the same time on {day_name} at {slot_name}",
                "entries": [class_slots[ckey], entry],
            })
        else:
            class_slots[ckey] = entry

    if faculty_subjects:
        pref_map = {}
        for fs in faculty_subjects:
            cid = fs.get("class_id")
            sid = fs.get("subject_id")
            fid = fs.get("faculty_id")
            pref_map[(cid, sid, fid)] = (
                fs.get("preference_type") or "none",
                fs.get("preferred_day"),
                fs.get("preferred_period")
            )
            if cid is None:
                pref_map[(None, sid, fid)] = (
                    fs.get("preference_type") or "none",
                    fs.get("preferred_day"),
                    fs.get("preferred_period")
                )

        afternoon_threshold = 3
        try:
            for i, slot_str in enumerate(time_slots):
                start_str = slot_str.split('-')[0].strip()
                start_min = parse_time_to_minutes(start_str)
                if start_min >= 780:  # 1:00 PM / 13:00
                    afternoon_threshold = i
                    break
        except Exception:
            pass

        for entry in schedule:
            cid = entry["class_id"]
            sid = entry["subject_id"]
            fid = entry["faculty_id"]
            pref = pref_map.get((cid, sid, fid))
            if not pref:
                pref = pref_map.get((None, sid, fid))

            if pref:
                pref_type, pref_day, pref_period = pref
                if pref_type != "none":
                    violation_reasons = []
                    
                    if pref_type == "morning" and entry["time_slot"] >= afternoon_threshold:
                        slot_name = time_slots[entry['time_slot']] if entry['time_slot'] < len(time_slots) else f"Slot {entry['time_slot']}"
                        violation_reasons.append(f"preferred session is Morning (assigned to afternoon slot {slot_name})")
                    elif pref_type == "afternoon" and entry["time_slot"] < afternoon_threshold:
                        slot_name = time_slots[entry['time_slot']] if entry['time_slot'] < len(time_slots) else f"Slot {entry['time_slot']}"
                        violation_reasons.append(f"preferred session is Afternoon (assigned to morning slot {slot_name})")
                    elif pref_type == "specific" and pref_period is not None and entry["time_slot"] != pref_period:
                        slot_name = time_slots[pref_period] if pref_period < len(time_slots) else f"Slot {pref_period}"
                        assigned_name = time_slots[entry['time_slot']] if entry['time_slot'] < len(time_slots) else f"Slot {entry['time_slot']}"
                        violation_reasons.append(f"preferred period is {slot_name} (assigned to {assigned_name})")
                        
                    if pref_day is not None and entry["day"] != pref_day:
                        day_name = days[pref_day] if pref_day < len(days) else f"Day {pref_day}"
                        assigned_day_name = days[entry['day']] if entry['day'] < len(days) else entry['day']
                        violation_reasons.append(f"preferred day is {day_name} (assigned to {assigned_day_name})")

                    if violation_reasons:
                        conflicts.append({
                            "type": "Preference Violation",
                            "severity": "high" if pref_type == "specific" else "low",
                            "description": f"Assignment does not match preferences: {', '.join(violation_reasons)}",
                            "entries": [entry]
                        })

    return conflicts
