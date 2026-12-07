"""Unit tests for the CSP Timetable Engine and conflict detection."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.ai_engine import (
    OccupancyTracker,
    TimetableGenerator,
    detect_conflicts,
    parse_time_to_minutes,
)
from backend.config import CONFIG_PARAMS


class TestTimeParsing(unittest.TestCase):
    def test_parse_am_pm_and_institutional_hours(self):
        self.assertEqual(parse_time_to_minutes("09:00 AM"), 9 * 60)
        self.assertEqual(parse_time_to_minutes("12:30 PM"), 12 * 60 + 30)
        self.assertEqual(parse_time_to_minutes("12:00 AM"), 0)
        self.assertEqual(parse_time_to_minutes("02:00 PM"), 14 * 60)
        # 1..7 without AM/PM assumes afternoon institutional schedule
        self.assertEqual(parse_time_to_minutes("02:00"), 14 * 60)
        self.assertEqual(parse_time_to_minutes("10:00"), 10 * 60)

    def test_parse_invalid_time_returns_zero(self):
        self.assertEqual(parse_time_to_minutes("invalid"), 0)
        self.assertEqual(parse_time_to_minutes("xx:yy"), 0)


class TestOccupancyTracker(unittest.TestCase):
    def test_occupy_release_and_day_counts(self):
        slots = ["09:00 - 10:00", "10:00 - 11:00", "11:00 - 12:00"]
        tracker = OccupancyTracker(time_slots=slots, common_subjects={99}, room_id_to_name={1: "M101", 2: "M102"})

        self.assertTrue(tracker.is_available(faculty_id=1, room_id=1, class_id=1, day=0, slot=0, subject_id=10))
        tracker.occupy(faculty_id=1, room_id=1, class_id=1, subject_id=10, day=0, slot=0)

        self.assertEqual(tracker.get_class_lectures_on_day(1, 0), 1)
        self.assertEqual(tracker.get_faculty_lectures_on_day(1, 0), 1)
        self.assertEqual(tracker.get_class_subject_day_count(1, 10, 0), 1)

        # Faculty, room, and class conflicts are blocked
        self.assertFalse(tracker.is_available(faculty_id=1, room_id=2, class_id=2, day=0, slot=0, subject_id=11))
        self.assertFalse(tracker.is_available(faculty_id=2, room_id=1, class_id=2, day=0, slot=0, subject_id=11))
        self.assertFalse(tracker.is_available(faculty_id=2, room_id=2, class_id=1, day=0, slot=0, subject_id=11))

        tracker.release(faculty_id=1, room_id=1, class_id=1, subject_id=10, day=0, slot=0)
        self.assertEqual(tracker.get_class_lectures_on_day(1, 0), 0)
        self.assertEqual(tracker.get_faculty_lectures_on_day(1, 0), 0)
        self.assertTrue(tracker.is_available(faculty_id=1, room_id=1, class_id=1, day=0, slot=0, subject_id=10))

    def test_common_subject_allows_shared_faculty_and_room(self):
        tracker = OccupancyTracker(
            time_slots=["09:00 - 10:00", "10:00 - 11:00"],
            common_subjects={50},
            room_id_to_name={10: "SH2"},
        )
        tracker.occupy(faculty_id=5, room_id=10, class_id=1, subject_id=50, day=1, slot=0)
        # Second class sharing the same common subject can share faculty & hall at same slot
        self.assertTrue(tracker.is_available(faculty_id=5, room_id=10, class_id=2, day=1, slot=0, subject_id=50))
        # Different subject is still blocked
        self.assertFalse(tracker.is_available(faculty_id=5, room_id=10, class_id=2, day=1, slot=0, subject_id=51))


class TestTimetableGeneratorAndConflicts(unittest.TestCase):
    def setUp(self):
        self.days = ["Monday", "Tuesday", "Wednesday", "Thursday"]
        self.time_slots = [
            "09:00 - 10:00",
            "10:00 - 11:00",
            "01:00 - 02:00",
            "02:00 - 03:00",
        ]
        self.faculty = [
            {"id": 1, "name": "Dr. Alpha", "code": "AL", "max_hours_per_day": 5},
            {"id": 2, "name": "Dr. Beta", "code": "BE", "max_hours_per_day": 5},
            {"id": 3, "name": "Dr. Gamma", "code": "GA", "max_hours_per_day": 5},
            {"id": 4, "name": "Dr. Delta", "code": "DE", "max_hours_per_day": 5},
            {"id": 5, "name": "Dr. Epsilon", "code": "EP", "max_hours_per_day": 5},
        ]
        self.subjects = [
            {"id": 1, "name": "Algorithms", "code": "CS101", "subject_type": "theory", "hours_per_week": 4, "hours_per_day": 2, "color": "#667eea", "is_common": False},
            {"id": 2, "name": "Databases", "code": "CS102", "subject_type": "theory", "hours_per_week": 4, "hours_per_day": 2, "color": "#06b6d4", "is_common": False},
            {"id": 3, "name": "AI Lab", "code": "CS103L", "subject_type": "lab", "hours_per_week": 2, "hours_per_day": 2, "color": "#ec4899", "is_common": False},
            {"id": 4, "name": "Ethics", "code": "HU101", "subject_type": "theory", "hours_per_week": 2, "hours_per_day": 2, "color": "#10b981", "is_common": False},
            {"id": 5, "name": "Operating Systems", "code": "CS104", "subject_type": "theory", "hours_per_week": 4, "hours_per_day": 2, "color": "#f59e0b", "is_common": False},
        ]
        self.rooms = [
            {"id": 1, "name": "M101", "capacity": 60, "is_lab": False},
            {"id": 2, "name": "M102", "capacity": 60, "is_lab": False},
            {"id": 3, "name": "HPC Lab", "capacity": 40, "is_lab": True},
        ]
        self.classes = [
            {"id": 1, "name": "AI-A", "branch": "AI", "semester": 6},
        ]
        self.faculty_subjects = [
            {"faculty_id": 1, "subject_id": 1, "class_id": None, "preference_type": "none"},
            {"faculty_id": 2, "subject_id": 2, "class_id": None, "preference_type": "none"},
            {"faculty_id": 3, "subject_id": 3, "class_id": None, "preference_type": "none"},
            {"faculty_id": 4, "subject_id": 4, "class_id": None, "preference_type": "none"},
            {"faculty_id": 5, "subject_id": 5, "class_id": None, "preference_type": "none"},
        ]
        self.class_subjects = [
            {"class_id": 1, "subject_id": 1, "hours_per_week": 4},
            {"class_id": 1, "subject_id": 2, "hours_per_week": 4},
            {"class_id": 1, "subject_id": 3, "hours_per_week": 2},
            {"class_id": 1, "subject_id": 4, "hours_per_week": 2},
            {"class_id": 1, "subject_id": 5, "hours_per_week": 4},
        ]

    def test_generate_conflict_free_schedule(self):
        orig_lunch = CONFIG_PARAMS.get("lunch_after")
        orig_sb1 = CONFIG_PARAMS.get("short_break_after")
        orig_sb2 = CONFIG_PARAMS.get("short_break_2_after")
        CONFIG_PARAMS["lunch_after"] = 2
        CONFIG_PARAMS["short_break_after"] = 0
        CONFIG_PARAMS["short_break_2_after"] = 0
        try:
            import random
            random.seed(42)
            generator = TimetableGenerator(
                faculty=self.faculty,
                subjects=self.subjects,
                rooms=self.rooms,
                classes=self.classes,
                faculty_subjects=self.faculty_subjects,
                class_subjects=self.class_subjects,
                days=self.days,
                time_slots=self.time_slots,
            )
            schedule, fitness, hard_violations, soft_score, gen_time, _ = generator.generate(
                max_iterations=500,
                min_runtime=1.0,
            )

            self.assertGreater(len(schedule), 0)
            self.assertEqual(hard_violations, 0)
            self.assertGreaterEqual(fitness, 0.0)
            self.assertLessEqual(fitness, 100.0)
            self.assertGreaterEqual(soft_score, 0.0)
            self.assertLessEqual(soft_score, 100.0)
            self.assertGreaterEqual(gen_time, 0.0)

            # Labs must be assigned to the lab room (id=3)
            lab_entries = [e for e in schedule if e["subject_id"] == 3]
            self.assertEqual(len(lab_entries), 2)
            self.assertTrue(all(e["room_id"] == 3 for e in lab_entries))

            conflicts = detect_conflicts(
                schedule,
                days=self.days,
                time_slots=self.time_slots,
                faculty_subjects=self.faculty_subjects,
                subjects=self.subjects,
                class_subjects=self.class_subjects,
                rooms=self.rooms,
                classes=self.classes,
            )
            self.assertEqual(conflicts, [])
        finally:
            CONFIG_PARAMS["lunch_after"] = orig_lunch
            CONFIG_PARAMS["short_break_after"] = orig_sb1
            CONFIG_PARAMS["short_break_2_after"] = orig_sb2

    def test_detect_conflicts_identifies_overlaps_and_preferences(self):
        prefs = [
            {"faculty_id": 4, "subject_id": 4, "class_id": None, "preference_type": "specific", "preferred_day": 0, "preferred_period": 0},
        ]
        bad_schedule = [
            # Faculty overlap & room double-booking on day 0 slot 0
            {"class_id": 1, "faculty_id": 1, "subject_id": 1, "room_id": 1, "day": 0, "time_slot": 0},
            {"class_id": 2, "faculty_id": 1, "subject_id": 1, "room_id": 1, "day": 0, "time_slot": 0},
            # Class overlap on class 1 day 1 slot 1 + preference violation for subject 4 (prefers day 0, slot 0)
            {"class_id": 1, "faculty_id": 4, "subject_id": 4, "room_id": 1, "day": 1, "time_slot": 1},
            {"class_id": 1, "faculty_id": 2, "subject_id": 2, "room_id": 2, "day": 1, "time_slot": 1},
        ]
        conflicts = detect_conflicts(
            bad_schedule,
            days=self.days,
            time_slots=self.time_slots,
            faculty_subjects=prefs,
            subjects=self.subjects,
            class_subjects=self.class_subjects,
            rooms=self.rooms,
            classes=self.classes,
        )
        types = {c["type"] for c in conflicts}
        self.assertIn("Faculty Overlap", types)
        self.assertIn("Room Double-Booking", types)
        self.assertIn("Class Overlap", types)
        self.assertIn("Preference Violation", types)


if __name__ == "__main__":
    unittest.main()
