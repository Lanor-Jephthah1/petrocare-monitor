import tempfile
import unittest
from pathlib import Path

import app as petro_app


class PetroCareTestCase(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        temp_path = Path(self.tempdir.name)
        petro_app.DB_PATH = temp_path / "test_petrocare.db"
        petro_app.UPLOAD_DIR = temp_path / "uploads"
        self.app = petro_app.create_app()
        self.client = self.app.test_client()

    def tearDown(self):
        self.tempdir.cleanup()

    def test_dashboard_and_api_available(self):
        home = self.client.get("/")
        api = self.client.get("/api/dashboard")
        self.assertEqual(home.status_code, 200)
        self.assertEqual(api.status_code, 200)
        self.assertIsInstance(api.get_json(), list)

    def test_create_asset_flow(self):
        resp = self.client.post(
            "/assets",
            data={
                "name": "Pipeline X-22",
                "type": "Pipeline",
                "location": "Delta East",
                "installed_year": 2012,
                "condition_score": 80,
                "status": "Operational",
                "last_service_date": "2026-02-20",
            },
        )
        self.assertEqual(resp.status_code, 302)
        home = self.client.get("/")
        self.assertIn(b"Pipeline X-22", home.data)

    def test_create_and_complete_maintenance(self):
        create = self.client.post(
            "/maintenance",
            data={
                "asset_id": 1,
                "title": "Valve Pressure Test",
                "due_date": "2026-03-15",
                "priority": "High",
                "notes": "Semester test workflow",
            },
        )
        self.assertEqual(create.status_code, 302)

        with petro_app.get_db() as conn:
            task = conn.execute(
                "SELECT id FROM maintenance_tasks WHERE title = ? ORDER BY id DESC LIMIT 1",
                ("Valve Pressure Test",),
            ).fetchone()
            self.assertIsNotNone(task)
            task_id = task["id"]

        done = self.client.post(f"/maintenance/{task_id}/complete")
        self.assertEqual(done.status_code, 302)

        with petro_app.get_db() as conn:
            status = conn.execute(
                "SELECT status FROM maintenance_tasks WHERE id = ?", (task_id,)
            ).fetchone()["status"]
        self.assertEqual(status, "Completed")

    def test_incident_and_inspection_submission(self):
        incident = self.client.post(
            "/incidents",
            data={
                "asset_id": 1,
                "reporter": "Test User",
                "gps_lat": "4.212",
                "gps_lng": "6.811",
                "severity": "High",
                "description": "Automated incident test",
            },
        )
        inspection = self.client.post(
            "/inspections",
            data={
                "asset_id": 1,
                "inspector": "QA Engineer",
                "damage_tag": "Corrosion",
                "notes": "Automated inspection test",
            },
        )
        self.assertEqual(incident.status_code, 302)
        self.assertEqual(inspection.status_code, 302)

        with petro_app.get_db() as conn:
            incident_count = conn.execute(
                "SELECT COUNT(*) AS c FROM incidents WHERE description = ?",
                ("Automated incident test",),
            ).fetchone()["c"]
            inspection_count = conn.execute(
                "SELECT COUNT(*) AS c FROM inspections WHERE notes = ?",
                ("Automated inspection test",),
            ).fetchone()["c"]
        self.assertEqual(incident_count, 1)
        self.assertEqual(inspection_count, 1)

    def test_predictive_alert_generation(self):
        for _ in range(5):
            resp = self.client.post(
                "/api/readings",
                json={
                    "asset_id": 1,
                    "pressure": 140,
                    "temperature": 96,
                    "corrosion_rate": 0.48,
                },
            )
            self.assertEqual(resp.status_code, 200)

        with petro_app.get_db() as conn:
            alert_count = conn.execute(
                "SELECT COUNT(*) AS c FROM alerts WHERE asset_id = ? AND resolved = 0",
                (1,),
            ).fetchone()["c"]
            distinct_keys = conn.execute(
                "SELECT COUNT(DISTINCT alert_key) AS c FROM alerts WHERE asset_id = ? AND resolved = 0",
                (1,),
            ).fetchone()["c"]
        self.assertGreaterEqual(alert_count, 1)
        self.assertLessEqual(alert_count, 4)
        self.assertEqual(alert_count, distinct_keys)

    def test_student_contributor_crud(self):
        create = self.client.post(
            "/students",
            data={
                "full_name": "Ada Nwosu",
                "matric_no": "PET/23/019",
                "department": "Petroleum Engineering",
                "course": "B.Eng",
                "role": "Backend",
                "contribution": "Implemented API routes and tests",
            },
        )
        self.assertEqual(create.status_code, 302)

        with petro_app.get_db() as conn:
            row = conn.execute(
                "SELECT id, full_name FROM students WHERE matric_no = ?",
                ("PET/23/019",),
            ).fetchone()
            self.assertIsNotNone(row)
            sid = row["id"]

        update = self.client.post(
            f"/students/{sid}/update",
            data={
                "full_name": "Ada N. Nwosu",
                "matric_no": "PET/23/019",
                "department": "Petroleum Engineering",
                "course": "B.Eng",
                "role": "Backend + QA",
                "contribution": "Implemented API routes, tests, and bug fixes",
            },
        )
        self.assertEqual(update.status_code, 302)

        with petro_app.get_db() as conn:
            updated = conn.execute("SELECT role FROM students WHERE id = ?", (sid,)).fetchone()
            self.assertEqual(updated["role"], "Backend + QA")

        delete = self.client.post(f"/students/{sid}/delete")
        self.assertEqual(delete.status_code, 302)

        with petro_app.get_db() as conn:
            count = conn.execute("SELECT COUNT(*) AS c FROM students WHERE id = ?", (sid,)).fetchone()["c"]
            self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
