"""API, security, validation, export, and accessibility smoke tests."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import backend.config as config_mod
import backend.main as main_mod
from backend.models import Base
from tests.asgi_client import ASGITestClient


class TestTimetableAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls._db_path = os.path.join(cls._tmpdir.name, "test_timetable.db")
        cls._config_path = os.path.join(cls._tmpdir.name, "test_config.json")

        cls._orig_config_path = config_mod.CONFIG_PATH
        config_mod.CONFIG_PATH = cls._config_path
        config_mod.save_config(
            ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
            ["09:00 - 10:00", "10:00 - 11:00", "11:00 - 12:00", "01:00 - 02:00", "02:00 - 03:00"],
        )

        cls._engine = create_engine(
            f"sqlite:///{cls._db_path}",
            connect_args={"check_same_thread": False},
        )
        cls._TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=cls._engine)
        Base.metadata.create_all(bind=cls._engine)

        def override_get_db():
            db = cls._TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        cls._orig_min_runtime = os.environ.get("TIMETABLE_MIN_RUNTIME")
        os.environ["TIMETABLE_MIN_RUNTIME"] = "0.0"

        main_mod.app.dependency_overrides[main_mod.get_db] = override_get_db
        cls.client = ASGITestClient(main_mod.app)

    @classmethod
    def tearDownClass(cls):
        main_mod.app.dependency_overrides.clear()
        config_mod.CONFIG_PATH = cls._orig_config_path
        config_mod.load_config()
        if cls._orig_min_runtime is None:
            os.environ.pop("TIMETABLE_MIN_RUNTIME", None)
        else:
            os.environ["TIMETABLE_MIN_RUNTIME"] = cls._orig_min_runtime
        cls._engine.dispose()
        cls._tmpdir.cleanup()

    def setUp(self):
        # Reset rate limiter and tables between tests for full isolation
        main_mod._generate_rate_limiter.reset()
        with self._engine.begin() as conn:
            for table in reversed(Base.metadata.sorted_tables):
                conn.execute(table.delete())

    def _seed_minimal_entities(self):
        f = self.client.post("/api/faculty", json={
            "name": "=CMD|' /C calc'!A0",  # Also exercises CSV formula injection defense
            "code": "FAC1",
            "max_hours_per_day": 5,
        }).json()
        s = self.client.post("/api/subjects", json={
            "name": "Machine Learning",
            "code": "CS501",
            "subject_type": "theory",
            "hours_per_week": 2,
            "hours_per_day": 2,
            "color": "#667eea",
        }).json()
        r = self.client.post("/api/rooms", json={
            "name": "M101",
            "capacity": 60,
            "is_lab": False,
        }).json()
        c = self.client.post("/api/classes", json={
            "name": "AI-VI",
            "branch": "Artificial Intelligence",
            "semester": 6,
            "student_count": 60,
        }).json()
        self.client.post("/api/faculty-subjects", json={
            "faculty_id": f["id"],
            "subject_id": s["id"],
        })
        self.client.post("/api/class-subjects", json={
            "class_id": c["id"],
            "subject_id": s["id"],
            "hours_per_week": 2,
        })
        return f, s, r, c

    def test_security_headers_and_cors(self):
        resp = self.client.get("/api/constants")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(resp.headers.get("x-frame-options"), "SAMEORIGIN")
        self.assertEqual(resp.headers.get("x-permitted-cross-domain-policies"), "none")
        csp = resp.headers.get("content-security-policy", "")
        self.assertIn("default-src 'self'", csp)
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", csp)

        # Untrusted origin should not receive wildcard allow-origin
        cors_resp = self.client.options(
            "/api/stats",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
        )
        self.assertNotEqual(cors_resp.headers.get("access-control-allow-origin"), "*")

    def test_frontend_accessibility_markup(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.text
        self.assertIn('class="skip-link"', html)
        self.assertIn('role="dialog"', html)
        self.assertIn('aria-modal="true"', html)
        self.assertIn('aria-live="polite"', html)
        self.assertIn('aria-current="page"', html)
        self.assertNotRegex(html, r"\son(click|submit|change|keydown)=")

    def test_rate_limit_payload_limit_and_admin_guard(self):
        # Oversized payload rejected with 413
        too_big = self.client.post(
            "/api/faculty",
            json={"name": "A" * (main_mod.MAX_REQUEST_BYTES + 10), "code": "X"},
        )
        self.assertEqual(too_big.status_code, 413)

        # Optional ADMIN_API_KEY guards DELETE /api/timetables/all when configured
        orig_admin = os.environ.get("ADMIN_API_KEY")
        os.environ["ADMIN_API_KEY"] = "secret-admin-token"
        try:
            denied = self.client.delete("/api/timetables/all")
            self.assertEqual(denied.status_code, 403)
            allowed = self.client.delete("/api/timetables/all", headers={"X-Admin-Key": "secret-admin-token"})
            self.assertEqual(allowed.status_code, 200)
        finally:
            if orig_admin is None:
                os.environ.pop("ADMIN_API_KEY", None)
            else:
                os.environ["ADMIN_API_KEY"] = orig_admin

        # Rate limiter returns 429 when exceeded on /api/generate
        orig_limit = os.environ.get("RATE_LIMIT_GENERATE_PER_MIN")
        os.environ["RATE_LIMIT_GENERATE_PER_MIN"] = "1"
        main_mod._generate_rate_limiter.reset()
        try:
            first = self.client.post("/api/generate", json={"name": "R1"})
            self.assertEqual(first.status_code, 400)  # No classes seeded, still consumes 1 token
            second = self.client.post("/api/generate", json={"name": "R2"})
            self.assertEqual(second.status_code, 429)
            self.assertIn("retry-after", second.headers)
        finally:
            main_mod._generate_rate_limiter.reset()
            if orig_limit is None:
                os.environ.pop("RATE_LIMIT_GENERATE_PER_MIN", None)
            else:
                os.environ["RATE_LIMIT_GENERATE_PER_MIN"] = orig_limit

    def test_room_assigned_classes_and_settings_weekday_validation(self):
        bad_room = self.client.post("/api/rooms", json={"name": "R1", "assigned_classes": "1;DROP TABLE rooms"})
        self.assertEqual(bad_room.status_code, 422)
        ok_room = self.client.post("/api/rooms", json={"name": "R1", "assigned_classes": "1, 2"})
        self.assertEqual(ok_room.status_code, 200)

        bad_day = self.client.post("/api/settings", json={"days": ["Funday"], "time_slots": ["09:00 - 10:00"]})
        self.assertEqual(bad_day.status_code, 422)

    def test_faculty_validation_and_duplicate_code_rejection(self):
        bad = self.client.post("/api/faculty", json={"name": "   ", "code": "X1"})
        self.assertEqual(bad.status_code, 422)

        bad_hrs = self.client.post("/api/faculty", json={"name": "Dr. A", "code": "A1", "max_hours_per_day": 99})
        self.assertEqual(bad_hrs.status_code, 422)

        f1 = self.client.post("/api/faculty", json={"name": "Dr. One", "code": "ONE"})
        self.assertEqual(f1.status_code, 200)
        f2 = self.client.post("/api/faculty", json={"name": "Dr. Two", "code": "TWO"})
        self.assertEqual(f2.status_code, 200)

        dup_create = self.client.post("/api/faculty", json={"name": "Dr. Dup", "code": "ONE"})
        self.assertEqual(dup_create.status_code, 400)

        dup_update = self.client.put(f"/api/faculty/{f2.json()['id']}", json={"name": "Dr. Two", "code": "ONE"})
        self.assertEqual(dup_update.status_code, 400)

    def test_subject_validation_and_common_class_assignment(self):
        bad_color = self.client.post("/api/subjects", json={"name": "Test", "code": "T1", "color": "not-hex"})
        self.assertEqual(bad_color.status_code, 422)

        bad_type = self.client.post("/api/subjects", json={"name": "Test", "code": "T1", "subject_type": "invalid"})
        self.assertEqual(bad_type.status_code, 422)

        _, s, _, _ = self._seed_minimal_entities()
        c2 = self.client.post("/api/classes", json={"name": "DS-VI", "branch": "Data Science", "semester": 6}).json()
        s2 = self.client.post("/api/subjects", json={"name": "IPR", "code": "HU100", "hours_per_week": 1}).json()

        res = self.client.post("/api/class-subjects", json={
            "class_id": "ALL CLASSES",
            "subject_id": s2["id"],
            "hours_per_week": 1,
        })
        self.assertEqual(res.status_code, 200)

        listed = self.client.get("/api/class-subjects").json()
        common_rows = [row for row in listed if row["subject_id"] == s2["id"]]
        self.assertEqual(len(common_rows), 2)
        self.assertEqual({row["class_id"] for row in common_rows}, {1, c2["id"]})

        # Missing FK rejected cleanly
        missing_fk = self.client.post("/api/faculty-subjects", json={"faculty_id": 9999, "subject_id": s["id"]})
        self.assertEqual(missing_fk.status_code, 404)

    def test_generate_retrieve_manual_edit_csv_sanitize_and_delete(self):
        f, s, r, c = self._seed_minimal_entities()

        gen_resp = self.client.post("/api/generate", json={
            "name": "Test Schedule",
            "class_ids": [c["id"]],
            "max_iterations": 150,
        })
        self.assertEqual(gen_resp.status_code, 200)
        tt = gen_resp.json()
        tt_id = tt["id"]
        self.assertEqual(tt["conflicts"], [])
        self.assertEqual(tt["total_entries"], 2)

        # List & Detail & Conflicts
        list_resp = self.client.get("/api/timetables")
        self.assertEqual(list_resp.status_code, 200)
        self.assertEqual(list_resp.json()[0]["entry_count"], 2)

        detail_resp = self.client.get(f"/api/timetables/{tt_id}")
        self.assertEqual(detail_resp.status_code, 200)
        self.assertEqual(len(detail_resp.json()["entries"]), 2)

        conflicts_resp = self.client.get(f"/api/timetables/{tt_id}/conflicts")
        self.assertEqual(conflicts_resp.status_code, 200)
        self.assertEqual(conflicts_resp.json()["total"], 0)

        # CSV export neutralizes leading '=' formula injection
        csv_resp = self.client.get(f"/api/timetables/{tt_id}/export/csv")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("'=CMD|", csv_resp.text)

        # Manual entry CRUD recalculates stats
        create_entry = self.client.post("/api/timetable-entries", json={
            "timetable_id": tt_id,
            "class_id": c["id"],
            "faculty_id": f["id"],
            "subject_id": s["id"],
            "room_id": r["id"],
            "day": 4,
            "time_slot": 4,
        })
        self.assertEqual(create_entry.status_code, 200)
        entry_id = create_entry.json()["id"]

        upd_entry = self.client.put(f"/api/timetable-entries/{entry_id}", json={
            "faculty_id": f["id"],
            "subject_id": s["id"],
            "room_id": r["id"],
            "day": 3,
            "time_slot": 3,
        })
        self.assertEqual(upd_entry.status_code, 200)

        del_entry = self.client.delete(f"/api/timetable-entries/{entry_id}")
        self.assertEqual(del_entry.status_code, 200)

        # Delete timetable
        del_tt = self.client.delete(f"/api/timetables/{tt_id}")
        self.assertEqual(del_tt.status_code, 200)
        self.assertEqual(self.client.get(f"/api/timetables/{tt_id}").status_code, 404)

    def test_settings_validation_and_persistence(self):
        bad_settings = self.client.post("/api/settings", json={"days": [], "time_slots": ["09:00 - 10:00"]})
        self.assertEqual(bad_settings.status_code, 422)

        ok_settings = self.client.post("/api/settings", json={
            "days": ["Monday", "Tuesday"],
            "time_slots": ["09:00 - 10:00", "10:00 - 11:00"],
            "start_time": "09:00",
            "duration": 60,
            "count": 2,
            "period_break": 0,
            "short_break_after": 0,
            "short_break_duration": 0,
            "short_break_2_after": 0,
            "short_break_2_duration": 0,
            "lunch_after": 0,
            "lunch_duration": 0,
        })
        self.assertEqual(ok_settings.status_code, 200)
        self.assertEqual(ok_settings.json()["days"], ["Monday", "Tuesday"])

        fetched = self.client.get("/api/settings").json()
        self.assertEqual(fetched["time_slots"], ["09:00 - 10:00", "10:00 - 11:00"])


if __name__ == "__main__":
    unittest.main()
