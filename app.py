import os
import random
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from werkzeug.utils import secure_filename


BASE_DIR = Path(__file__).resolve().parent
IS_VERCEL = bool(os.environ.get("VERCEL"))
DB_PATH = (
    Path(os.environ.get("PETRO_DB_PATH", "/tmp/petrocare.db"))
    if IS_VERCEL
    else BASE_DIR / "petrocare.db"
)
UPLOAD_DIR = (
    Path(os.environ.get("PETRO_UPLOAD_DIR", "/tmp/petro_uploads"))
    if IS_VERCEL
    else BASE_DIR / "app" / "uploads"
)
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}


def create_app() -> Flask:
    app = Flask(__name__, template_folder="app/templates", static_folder="app/static")
    app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024
    app.config["UPLOAD_FOLDER"] = str(UPLOAD_DIR)
    app.secret_key = os.environ.get("FLASK_SECRET_KEY", "petrocare-dev-secret")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    init_db()
    seed_data()

    @app.get("/uploads/<path:filename>")
    def uploaded_file(filename: str):
        return send_from_directory(app.config["UPLOAD_FOLDER"], filename)

    @app.route("/")
    def dashboard():
        base_url = (
            os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
            or request.url_root.rstrip("/")
        )
        og_image_url = f"{base_url}{url_for('static', filename='og-petrocare.jpg')}"
        incident_notice_code = (request.args.get("incident_notice") or "").strip().lower()
        incident_notice = incident_notice_text(incident_notice_code) if incident_notice_code else None
        with get_db() as conn:
            sync_asset_statuses(conn)

            kpis = {
                "assets": conn.execute("SELECT COUNT(*) AS c FROM assets").fetchone()["c"],
                "open_alerts": conn.execute(
                    "SELECT COUNT(*) AS c FROM alerts WHERE resolved = 0"
                ).fetchone()["c"],
                "open_maintenance": conn.execute(
                    "SELECT COUNT(*) AS c FROM maintenance_tasks WHERE status != 'Completed'"
                ).fetchone()["c"],
                "open_incidents": conn.execute(
                    "SELECT COUNT(*) AS c FROM incidents WHERE status != 'Closed'"
                ).fetchone()["c"],
            }
            assets = conn.execute(
                """
                SELECT a.*,
                       MAX(sr.timestamp) AS last_sensor_time
                FROM assets a
                LEFT JOIN sensor_readings sr ON sr.asset_id = a.id
                GROUP BY a.id
                ORDER BY a.condition_score ASC
                """
            ).fetchall()
            alerts = conn.execute(
                """
                SELECT al.*, a.name AS asset_name
                FROM alerts al
                JOIN assets a ON a.id = al.asset_id
                WHERE al.resolved = 0
                ORDER BY al.created_at DESC
                LIMIT 12
                """
            ).fetchall()
            maintenance = conn.execute(
                """
                SELECT m.*, a.name AS asset_name
                FROM maintenance_tasks m
                JOIN assets a ON a.id = m.asset_id
                ORDER BY m.status, m.due_date ASC
                """
            ).fetchall()
            incidents = with_photo_urls(
                conn.execute(
                    """
                    SELECT i.*, a.name AS asset_name
                    FROM incidents i
                    JOIN assets a ON a.id = i.asset_id
                    ORDER BY i.reported_at DESC
                    LIMIT 12
                    """
                ).fetchall()
            )
            inspections = with_photo_urls(
                conn.execute(
                    """
                    SELECT ins.*, a.name AS asset_name
                    FROM inspections ins
                    JOIN assets a ON a.id = ins.asset_id
                    ORDER BY ins.inspected_at DESC
                    LIMIT 12
                    """
                ).fetchall()
            )
            telemetry_rows = build_telemetry_rows(conn)
            service_history = conn.execute(
                """
                SELECT sh.*, a.name AS asset_name
                FROM service_history sh
                JOIN assets a ON a.id = sh.asset_id
                ORDER BY sh.event_time DESC
                LIMIT 16
                """
            ).fetchall()
            students = conn.execute(
                """
                SELECT *
                FROM students
                ORDER BY created_at DESC
                """
            ).fetchall()

        return render_template(
            "dashboard.html",
            kpis=kpis,
            assets=assets,
            alerts=alerts,
            maintenance=maintenance,
            incidents=incidents,
            inspections=inspections,
            telemetry_rows=telemetry_rows,
            service_history=service_history,
            students=students,
            now=utc_now(),
            site_url=base_url,
            og_image_url=og_image_url,
            incident_notice=incident_notice,
        )

    @app.post("/assets")
    def create_asset():
        payload = request.form
        condition = clamp(to_int(payload.get("condition_score"), 70), 1, 100)
        status = derive_status_from_condition(condition)

        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO assets(name, type, location, installed_year, condition_score, status, last_service_date)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.get("name", "Unnamed Asset").strip() or "Unnamed Asset",
                    payload.get("type", "Unknown").strip() or "Unknown",
                    payload.get("location", "Unknown").strip() or "Unknown",
                    to_int(payload.get("installed_year"), utc_now().year),
                    condition,
                    status,
                    payload.get("last_service_date") or today_iso(),
                ),
            )
            asset_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
            # Auto-detect initial telemetry baseline from asset type and condition.
            pressure, temperature, corrosion = generate_initial_telemetry(
                payload.get("type", "Unknown"), condition
            )
            conn.execute(
                """
                INSERT INTO sensor_readings(asset_id, timestamp, pressure, temperature, corrosion_rate)
                VALUES (?, ?, ?, ?, ?)
                """,
                (asset_id, iso_now(), pressure, temperature, corrosion),
            )
            add_service_event(conn, asset_id, "Asset Registered", f"Initial condition score {condition}/100, status {status}.")
        evaluate_predictive_alerts()
        return redirect(url_for("dashboard"))

    @app.post("/assets/<int:asset_id>/update")
    def update_asset(asset_id: int):
        payload = request.form
        condition = clamp(to_int(payload.get("condition_score"), 70), 1, 100)
        status = derive_status_from_condition(condition)

        with get_db() as conn:
            exists = conn.execute("SELECT id FROM assets WHERE id = ?", (asset_id,)).fetchone()
            if not exists:
                return redirect(url_for("dashboard"))

            conn.execute(
                """
                UPDATE assets
                SET name = ?, type = ?, location = ?, installed_year = ?, condition_score = ?, status = ?, last_service_date = ?
                WHERE id = ?
                """,
                (
                    payload.get("name", "Unnamed Asset").strip() or "Unnamed Asset",
                    payload.get("type", "Unknown").strip() or "Unknown",
                    payload.get("location", "Unknown").strip() or "Unknown",
                    to_int(payload.get("installed_year"), utc_now().year),
                    condition,
                    status,
                    payload.get("last_service_date") or today_iso(),
                    asset_id,
                ),
            )
            add_service_event(
                conn,
                asset_id,
                "Asset Updated",
                f"Profile updated. Condition {condition}/100, status {status}.",
            )
        return redirect(url_for("dashboard"))

    @app.post("/assets/<int:asset_id>/delete")
    def delete_asset(asset_id: int):
        with get_db() as conn:
            exists = conn.execute("SELECT id FROM assets WHERE id = ?", (asset_id,)).fetchone()
            if not exists:
                return redirect(url_for("dashboard"))

            # Remove dependent records first to keep data consistent.
            conn.execute("DELETE FROM alerts WHERE asset_id = ?", (asset_id,))
            conn.execute("DELETE FROM sensor_readings WHERE asset_id = ?", (asset_id,))
            conn.execute("DELETE FROM inspections WHERE asset_id = ?", (asset_id,))
            conn.execute("DELETE FROM incidents WHERE asset_id = ?", (asset_id,))
            conn.execute("DELETE FROM maintenance_tasks WHERE asset_id = ?", (asset_id,))
            conn.execute("DELETE FROM service_history WHERE asset_id = ?", (asset_id,))
            conn.execute("DELETE FROM assets WHERE id = ?", (asset_id,))
        return redirect(url_for("dashboard"))

    @app.post("/inspections")
    def log_inspection():
        payload = request.form
        asset_id = to_int(payload.get("asset_id"), 0)
        if asset_id <= 0:
            return redirect(url_for("dashboard"))

        photo_path = save_upload("photo")
        notes = payload.get("notes", "").strip()
        tag = payload.get("damage_tag", "").strip()
        inspector = payload.get("inspector", "Field Engineer").strip() or "Field Engineer"

        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO inspections(asset_id, inspector, inspected_at, notes, damage_tag, photo_path)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    asset_id,
                    inspector,
                    iso_now(),
                    notes,
                    tag,
                    photo_path,
                ),
            )
            add_service_event(conn, asset_id, "Inspection Logged", f"Tag: {tag or 'General'}. Inspector: {inspector}.")
        return redirect(url_for("dashboard"))

    @app.post("/inspections/<int:inspection_id>/photo/delete")
    def delete_inspection_photo(inspection_id: int):
        with get_db() as conn:
            row = conn.execute(
                "SELECT id, asset_id, photo_path FROM inspections WHERE id = ?",
                (inspection_id,),
            ).fetchone()
            if not row:
                return redirect(url_for("dashboard"))
            photo_path = row["photo_path"]
            if photo_path:
                conn.execute(
                    "UPDATE inspections SET photo_path = NULL WHERE id = ?",
                    (inspection_id,),
                )
                cleanup_orphan_photo(conn, photo_path)
                add_service_event(conn, row["asset_id"], "Inspection Photo Deleted", "Inspection image removed.")
        return redirect(url_for("dashboard"))

    @app.post("/incidents")
    def report_incident():
        payload = request.form
        asset_id = to_int(payload.get("asset_id"), 0)
        if asset_id <= 0:
            return redirect(url_for("dashboard"))

        photo_path = save_upload("incident_photo")
        reporter = payload.get("reporter", "Technician").strip() or "Technician"
        severity = payload.get("severity", "Medium")
        description = payload.get("description", "").strip()

        with get_db() as conn:
            lat = parse_coordinate(payload.get("gps_lat"), -90, 90, 0.0)
            lng = parse_coordinate(payload.get("gps_lng"), -180, 180, 0.0)
            conn.execute(
                """
                INSERT INTO incidents(asset_id, reported_at, reporter, gps_lat, gps_lng, severity, description, status, photo_path)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    asset_id,
                    iso_now(),
                    reporter,
                    lat,
                    lng,
                    severity,
                    description,
                    "Open",
                    photo_path,
                ),
            )
            add_service_event(conn, asset_id, "Incident Reported", f"Severity: {severity}. {description[:80]}")
        return redirect(url_for("dashboard"))

    @app.post("/incidents/<int:incident_id>/update")
    def update_incident(incident_id: int):
        payload = request.form
        with get_db() as conn:
            incident = conn.execute(
                "SELECT asset_id, gps_lat, gps_lng, severity, status, description FROM incidents WHERE id = ?",
                (incident_id,),
            ).fetchone()
            if not incident:
                flash("Incident not found.", "error")
                return redirect(url_for("dashboard", incident_notice="not_found") + "#incidents")

            lat = parse_coordinate(payload.get("gps_lat"), -90, 90, None)
            lng = parse_coordinate(payload.get("gps_lng"), -180, 180, None)
            if lat is None or lng is None:
                flash("Invalid GPS coordinates. Latitude must be -90..90 and longitude -180..180.", "error")
                return redirect(url_for("dashboard", incident_notice="invalid_gps") + "#incidents")

            severity = payload.get("severity", "Medium")
            status = payload.get("status", "Open")
            description = payload.get("description", "").strip()

            has_change = any(
                [
                    float(incident["gps_lat"]) != float(lat),
                    float(incident["gps_lng"]) != float(lng),
                    incident["severity"] != severity,
                    incident["status"] != status,
                    (incident["description"] or "") != description,
                ]
            )
            if not has_change:
                flash("No changes detected for this incident.", "info")
                return redirect(url_for("dashboard", incident_notice="no_change") + "#incidents")

            conn.execute(
                """
                UPDATE incidents
                SET gps_lat = ?, gps_lng = ?, severity = ?, status = ?, description = ?
                WHERE id = ?
                """,
                (lat, lng, severity, status, description, incident_id),
            )
            add_service_event(
                conn,
                incident["asset_id"],
                "Incident Updated",
                f"Coordinates corrected to ({lat}, {lng}); severity {severity}; status {status}.",
            )
            flash("Incident updated successfully.", "success")
        return redirect(url_for("dashboard", incident_notice="updated") + "#incidents")

    @app.post("/incidents/<int:incident_id>/delete")
    def delete_incident(incident_id: int):
        with get_db() as conn:
            incident = conn.execute(
                "SELECT asset_id, photo_path FROM incidents WHERE id = ?", (incident_id,)
            ).fetchone()
            if not incident:
                flash("Incident not found.", "error")
                return redirect(url_for("dashboard"))
            conn.execute("DELETE FROM incidents WHERE id = ?", (incident_id,))
            if incident["photo_path"]:
                cleanup_orphan_photo(conn, incident["photo_path"])
            add_service_event(conn, incident["asset_id"], "Incident Deleted", "Incident record removed by user.")
            flash("Incident deleted.", "success")
        return redirect(url_for("dashboard"))

    @app.post("/incidents/<int:incident_id>/photo/delete")
    def delete_incident_photo(incident_id: int):
        with get_db() as conn:
            row = conn.execute(
                "SELECT id, asset_id, photo_path FROM incidents WHERE id = ?",
                (incident_id,),
            ).fetchone()
            if not row:
                flash("Incident not found.", "error")
                return redirect(url_for("dashboard"))
            photo_path = row["photo_path"]
            if photo_path:
                conn.execute(
                    "UPDATE incidents SET photo_path = NULL WHERE id = ?",
                    (incident_id,),
                )
                cleanup_orphan_photo(conn, photo_path)
                add_service_event(conn, row["asset_id"], "Incident Photo Deleted", "Incident image removed.")
                flash("Incident photo deleted.", "success")
        return redirect(url_for("dashboard"))

    @app.post("/students")
    def create_student():
        payload = request.form
        full_name = (payload.get("full_name") or "").strip()
        matric_no = (payload.get("matric_no") or "").strip()
        if not full_name or not matric_no:
            flash("Student name and matric number are required.", "error")
            return redirect(url_for("dashboard"))

        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO students(full_name, matric_no, department, course, role, contribution, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    full_name,
                    matric_no,
                    (payload.get("department") or "").strip(),
                    (payload.get("course") or "").strip(),
                    (payload.get("role") or "").strip(),
                    (payload.get("contribution") or "").strip(),
                    iso_now(),
                ),
            )
        flash("Student contributor added.", "success")
        return redirect(url_for("dashboard"))

    @app.post("/students/<int:student_id>/update")
    def update_student(student_id: int):
        payload = request.form
        full_name = (payload.get("full_name") or "").strip()
        matric_no = (payload.get("matric_no") or "").strip()
        if not full_name or not matric_no:
            flash("Student name and matric number are required.", "error")
            return redirect(url_for("dashboard"))

        with get_db() as conn:
            exists = conn.execute("SELECT id FROM students WHERE id = ?", (student_id,)).fetchone()
            if not exists:
                flash("Student record not found.", "error")
                return redirect(url_for("dashboard"))
            conn.execute(
                """
                UPDATE students
                SET full_name = ?, matric_no = ?, department = ?, course = ?, role = ?, contribution = ?
                WHERE id = ?
                """,
                (
                    full_name,
                    matric_no,
                    (payload.get("department") or "").strip(),
                    (payload.get("course") or "").strip(),
                    (payload.get("role") or "").strip(),
                    (payload.get("contribution") or "").strip(),
                    student_id,
                ),
            )
        flash("Student contributor updated.", "success")
        return redirect(url_for("dashboard"))

    @app.post("/students/<int:student_id>/delete")
    def delete_student(student_id: int):
        with get_db() as conn:
            conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
        flash("Student contributor deleted.", "success")
        return redirect(url_for("dashboard"))

    @app.post("/maintenance")
    def create_maintenance():
        payload = request.form
        asset_id = to_int(payload.get("asset_id"), 0)
        if asset_id <= 0:
            return redirect(url_for("dashboard"))

        title = payload.get("title", "Inspection").strip() or "Inspection"
        due_date = payload.get("due_date") or today_iso()
        priority = payload.get("priority", "Medium")
        notes = payload.get("notes", "").strip()

        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO maintenance_tasks(asset_id, title, due_date, priority, status, notes)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (asset_id, title, due_date, priority, "Planned", notes),
            )
            add_service_event(conn, asset_id, "Maintenance Scheduled", f"{title} | Priority: {priority} | Due: {due_date}")
        return redirect(url_for("dashboard"))

    @app.post("/maintenance/<int:task_id>/complete")
    def complete_maintenance(task_id: int):
        with get_db() as conn:
            task = conn.execute(
                "SELECT asset_id, title FROM maintenance_tasks WHERE id = ?", (task_id,)
            ).fetchone()
            if not task:
                return redirect(url_for("dashboard"))

            completion_time = iso_now()
            conn.execute(
                """
                UPDATE maintenance_tasks
                SET status = 'Completed', completed_at = ?
                WHERE id = ?
                """,
                (completion_time, task_id),
            )
            conn.execute(
                "UPDATE assets SET last_service_date = ? WHERE id = ?",
                (today_iso(), task["asset_id"]),
            )
            add_service_event(conn, task["asset_id"], "Maintenance Completed", task["title"])
        return redirect(url_for("dashboard"))

    @app.post("/alerts/<int:alert_id>/resolve")
    def resolve_alert(alert_id: int):
        with get_db() as conn:
            alert = conn.execute(
                "SELECT asset_id, message FROM alerts WHERE id = ?", (alert_id,)
            ).fetchone()
            conn.execute("UPDATE alerts SET resolved = 1 WHERE id = ?", (alert_id,))
            if alert:
                add_service_event(conn, alert["asset_id"], "Alert Resolved", alert["message"])
        return redirect(url_for("dashboard"))

    @app.post("/simulate")
    def simulate_sensor_step():
        simulate_readings()
        evaluate_predictive_alerts()
        return redirect(url_for("dashboard"))

    @app.post("/api/readings")
    def add_sensor_reading():
        payload = request.get_json(silent=True) or {}
        required = {"asset_id", "pressure", "temperature", "corrosion_rate"}
        if not required.issubset(payload.keys()):
            return jsonify({"ok": False, "error": "Missing required telemetry fields."}), 400

        asset_id = to_int(payload.get("asset_id"), 0)
        if asset_id <= 0:
            return jsonify({"ok": False, "error": "asset_id must be a positive integer."}), 400

        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO sensor_readings(asset_id, timestamp, pressure, temperature, corrosion_rate)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    asset_id,
                    iso_now(),
                    to_float(payload.get("pressure"), 0.0),
                    to_float(payload.get("temperature"), 0.0),
                    to_float(payload.get("corrosion_rate"), 0.0),
                ),
            )
        evaluate_predictive_alerts()
        return jsonify({"ok": True})

    @app.get("/api/dashboard")
    def dashboard_api():
        with get_db() as conn:
            rows = conn.execute(
                """
                SELECT a.name, sr.timestamp, sr.pressure, sr.temperature, sr.corrosion_rate
                FROM sensor_readings sr
                JOIN assets a ON a.id = sr.asset_id
                ORDER BY sr.timestamp DESC
                LIMIT 30
                """
            ).fetchall()
        return jsonify([dict(r) for r in rows])

    return app


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS assets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                type TEXT NOT NULL,
                location TEXT NOT NULL,
                installed_year INTEGER NOT NULL,
                condition_score INTEGER NOT NULL,
                status TEXT NOT NULL,
                last_service_date TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sensor_readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                asset_id INTEGER NOT NULL,
                timestamp TEXT NOT NULL,
                pressure REAL NOT NULL,
                temperature REAL NOT NULL,
                corrosion_rate REAL NOT NULL,
                FOREIGN KEY(asset_id) REFERENCES assets(id)
            );

            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                asset_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                level TEXT NOT NULL,
                message TEXT NOT NULL,
                alert_key TEXT,
                resolved INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY(asset_id) REFERENCES assets(id)
            );

            CREATE TABLE IF NOT EXISTS inspections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                asset_id INTEGER NOT NULL,
                inspector TEXT NOT NULL,
                inspected_at TEXT NOT NULL,
                notes TEXT NOT NULL,
                damage_tag TEXT NOT NULL,
                photo_path TEXT,
                FOREIGN KEY(asset_id) REFERENCES assets(id)
            );

            CREATE TABLE IF NOT EXISTS incidents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                asset_id INTEGER NOT NULL,
                reported_at TEXT NOT NULL,
                reporter TEXT NOT NULL,
                gps_lat REAL NOT NULL,
                gps_lng REAL NOT NULL,
                severity TEXT NOT NULL,
                description TEXT NOT NULL,
                status TEXT NOT NULL,
                photo_path TEXT,
                FOREIGN KEY(asset_id) REFERENCES assets(id)
            );

            CREATE TABLE IF NOT EXISTS maintenance_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                asset_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                due_date TEXT NOT NULL,
                priority TEXT NOT NULL,
                status TEXT NOT NULL,
                notes TEXT NOT NULL,
                completed_at TEXT,
                FOREIGN KEY(asset_id) REFERENCES assets(id)
            );

            CREATE TABLE IF NOT EXISTS service_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                asset_id INTEGER NOT NULL,
                event_time TEXT NOT NULL,
                event_type TEXT NOT NULL,
                details TEXT NOT NULL,
                FOREIGN KEY(asset_id) REFERENCES assets(id)
            );

            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                matric_no TEXT NOT NULL,
                department TEXT NOT NULL DEFAULT '',
                course TEXT NOT NULL DEFAULT '',
                role TEXT NOT NULL DEFAULT '',
                contribution TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            """
        )
        ensure_column_exists(conn, "alerts", "alert_key", "TEXT")


def ensure_column_exists(
    conn: sqlite3.Connection, table_name: str, column_name: str, column_def: str
) -> None:
    cols = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    existing = {c["name"] for c in cols}
    if column_name not in existing:
        conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_def}")


def seed_data() -> None:
    with get_db() as conn:
        count = conn.execute("SELECT COUNT(*) AS c FROM assets").fetchone()["c"]
        if count > 0:
            return

        seeds = [
            ("Pipeline A-12", "Pipeline", "Delta North", 2001, 61, "2025-11-30"),
            ("Wellhead K-09", "Well", "Kappa Field", 1998, 54, "2025-10-22"),
            ("Compressor C-4", "Compressor", "Refinery West", 2007, 73, "2025-12-10"),
            ("Valve Cluster V-88", "Valve", "Delta South", 1995, 49, "2025-09-15"),
        ]
        assets = [
            (name, t, loc, yr, score, derive_status_from_condition(score), service)
            for name, t, loc, yr, score, service in seeds
        ]
        conn.executemany(
            """
            INSERT INTO assets(name, type, location, installed_year, condition_score, status, last_service_date)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            assets,
        )
        ids = [r["id"] for r in conn.execute("SELECT id FROM assets").fetchall()]

        for asset_id in ids:
            base_pressure = random.uniform(65, 110)
            base_temp = random.uniform(30, 70)
            base_corrosion = random.uniform(0.08, 0.3)
            for i in range(8):
                ts = utc_now() - timedelta(hours=(8 - i))
                conn.execute(
                    """
                    INSERT INTO sensor_readings(asset_id, timestamp, pressure, temperature, corrosion_rate)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        asset_id,
                        ts.isoformat(timespec="seconds"),
                        round(base_pressure + random.uniform(-8, 12), 2),
                        round(base_temp + random.uniform(-5, 9), 2),
                        round(base_corrosion + random.uniform(-0.03, 0.07), 3),
                    ),
                )

        conn.executemany(
            """
            INSERT INTO maintenance_tasks(asset_id, title, due_date, priority, status, notes)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (1, "Corrosion scan", "2026-03-05", "High", "Planned", "Ultrasonic thickness test around flange joints"),
                (2, "Casing integrity check", "2026-03-02", "Critical", "In Progress", "Pressure-test sequence in progress"),
                (3, "Filter replacement", "2026-03-10", "Medium", "Planned", "Procurement confirmed and stock ready"),
                (4, "Valve actuator calibration", "2026-03-06", "High", "Planned", "Calibrate stroke timing and fail-safe response"),
            ],
        )

        conn.executemany(
            """
            INSERT INTO inspections(asset_id, inspector, inspected_at, notes, damage_tag, photo_path)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    1,
                    "Engr. M. Yusuf",
                    (utc_now() - timedelta(days=2)).isoformat(timespec="seconds"),
                    "External visual and UT inspection found mild corrosion near section A12 weld. No active leak detected.",
                    "Corrosion",
                    None,
                ),
                (
                    2,
                    "Engr. D. Obi",
                    (utc_now() - timedelta(days=1, hours=5)).isoformat(timespec="seconds"),
                    "Casing annulus pressure fluctuations observed. Integrity still acceptable but requires close watch.",
                    "Pressure Anomaly",
                    None,
                ),
                (
                    4,
                    "Tech. F. Adebayo",
                    (utc_now() - timedelta(hours=20)).isoformat(timespec="seconds"),
                    "Valve stem movement slightly delayed during manual test. Suggested actuator calibration.",
                    "Mechanical Fatigue",
                    None,
                ),
            ],
        )

        conn.executemany(
            """
            INSERT INTO incidents(asset_id, reported_at, reporter, gps_lat, gps_lng, severity, description, status, photo_path)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    1,
                    (utc_now() - timedelta(days=1)).isoformat(timespec="seconds"),
                    "Ops Team Alpha",
                    4.1201,
                    6.8891,
                    "High",
                    "Minor leak observed near flange. Area isolated.",
                    "Open",
                    None,
                ),
                (
                    2,
                    (utc_now() - timedelta(hours=18)).isoformat(timespec="seconds"),
                    "Field Unit Kappa",
                    4.2024,
                    6.9022,
                    "Medium",
                    "Short pressure spike alarm triggered at wellhead. Cause traced to transient flow variation.",
                    "Under Review",
                    None,
                ),
            ],
        )

        for asset_id in ids:
            add_service_event(conn, asset_id, "Seeded Baseline", "Asset profile initialized with telemetry history.")


def save_upload(field_name: str) -> str | None:
    file = request.files.get(field_name)
    if not file or not file.filename:
        return None
    if not allowed_upload(file.filename):
        return None

    filename = f"{utc_now().strftime('%Y%m%d%H%M%S')}_{secure_filename(file.filename)}"
    path = UPLOAD_DIR / filename
    file.save(path)
    return filename


def simulate_readings() -> None:
    with get_db() as conn:
        assets = conn.execute("SELECT id FROM assets").fetchall()
        for asset in assets:
            latest = conn.execute(
                """
                SELECT pressure, temperature, corrosion_rate
                FROM sensor_readings
                WHERE asset_id = ?
                ORDER BY timestamp DESC
                LIMIT 1
                """,
                (asset["id"],),
            ).fetchone()
            if latest:
                pressure = max(30.0, latest["pressure"] + random.uniform(-6, 10))
                temperature = max(10.0, latest["temperature"] + random.uniform(-4, 8))
                corrosion = max(0.01, latest["corrosion_rate"] + random.uniform(-0.02, 0.06))
            else:
                pressure = random.uniform(60, 95)
                temperature = random.uniform(25, 55)
                corrosion = random.uniform(0.05, 0.25)

            conn.execute(
                """
                INSERT INTO sensor_readings(asset_id, timestamp, pressure, temperature, corrosion_rate)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    asset["id"],
                    iso_now(),
                    round(pressure, 2),
                    round(temperature, 2),
                    round(corrosion, 3),
                ),
            )


def evaluate_predictive_alerts() -> None:
    with get_db() as conn:
        assets = conn.execute("SELECT id FROM assets").fetchall()
        for asset in assets:
            rows = conn.execute(
                """
                SELECT pressure, temperature, corrosion_rate
                FROM sensor_readings
                WHERE asset_id = ?
                ORDER BY timestamp DESC
                LIMIT 5
                """,
                (asset["id"],),
            ).fetchall()
            if len(rows) < 3:
                continue

            avg_pressure = sum(r["pressure"] for r in rows) / len(rows)
            avg_temperature = sum(r["temperature"] for r in rows) / len(rows)
            avg_corrosion = sum(r["corrosion_rate"] for r in rows) / len(rows)
            checks = []
            if avg_pressure > 120:
                checks.append(
                    (
                        "pressure_high",
                        "High",
                        f"Pressure trend is high ({avg_pressure:.1f} bar).",
                        "Pressure trend is high%",
                    )
                )
            if avg_temperature > 85:
                checks.append(
                    (
                        "temperature_high",
                        "High",
                        f"Temperature trend is high ({avg_temperature:.1f} C).",
                        "Temperature trend is high%",
                    )
                )
            if avg_corrosion > 0.35:
                checks.append(
                    (
                        "corrosion_critical",
                        "Critical",
                        f"Corrosion trend is critical ({avg_corrosion:.2f} mm/yr).",
                        "Corrosion trend is critical%",
                    )
                )
            if rows[0]["corrosion_rate"] - rows[-1]["corrosion_rate"] > 0.12:
                checks.append(
                    (
                        "corrosion_rise",
                        "Medium",
                        "Corrosion rate is rising quickly in recent readings.",
                        "Corrosion rate is rising quickly%",
                    )
                )

            for alert_key, level, message, legacy_prefix in checks:
                existing = conn.execute(
                    """
                    SELECT id
                    FROM alerts
                    WHERE asset_id = ?
                      AND resolved = 0
                      AND (alert_key = ? OR (alert_key IS NULL AND message LIKE ?))
                    ORDER BY id ASC
                    """,
                    (asset["id"], alert_key, legacy_prefix),
                ).fetchall()

                if existing:
                    primary_id = existing[0]["id"]
                    conn.execute(
                        """
                        UPDATE alerts
                        SET created_at = ?, level = ?, message = ?, alert_key = ?
                        WHERE id = ?
                        """,
                        (iso_now(), level, message, alert_key, primary_id),
                    )
                    for duplicate in existing[1:]:
                        conn.execute(
                            "UPDATE alerts SET resolved = 1 WHERE id = ?",
                            (duplicate["id"],),
                        )
                else:
                    conn.execute(
                        """
                        INSERT INTO alerts(asset_id, created_at, level, message, alert_key, resolved)
                        VALUES (?, ?, ?, ?, ?, 0)
                        """,
                        (
                            asset["id"],
                            iso_now(),
                            level,
                            message,
                            alert_key,
                        ),
                    )


def build_telemetry_rows(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT a.id,
               a.name,
               a.status,
               a.condition_score
        FROM assets a
        ORDER BY a.condition_score ASC
        """
    ).fetchall()

    out = []
    for row in rows:
        rec = dict(row)
        readings = conn.execute(
            """
            SELECT pressure, temperature, corrosion_rate, timestamp
            FROM sensor_readings
            WHERE asset_id = ?
            ORDER BY timestamp DESC
            LIMIT 5
            """,
            (rec["id"],),
        ).fetchall()

        if not readings:
            rec["pressure"] = 0.0
            rec["temperature"] = 0.0
            rec["corrosion_rate"] = 0.0
            rec["timestamp"] = None
            rec["risk_score"] = 0
            rec["risk_band"] = "Stable"
            rec["recommended_action"] = "No telemetry yet, collect baseline readings"
            out.append(rec)
            continue

        avg_pressure = sum(r["pressure"] for r in readings) / len(readings)
        avg_temp = sum(r["temperature"] for r in readings) / len(readings)
        avg_corr = sum(r["corrosion_rate"] for r in readings) / len(readings)
        corr_delta = readings[0]["corrosion_rate"] - readings[-1]["corrosion_rate"]
        risk_score = calculate_risk_score(avg_pressure, avg_temp, avg_corr, corr_delta)
        rec["pressure"] = round(avg_pressure, 1)
        rec["temperature"] = round(avg_temp, 1)
        rec["corrosion_rate"] = round(avg_corr, 3)
        rec["timestamp"] = readings[0]["timestamp"]
        rec["risk_score"] = risk_score
        rec["risk_band"] = classify_risk(risk_score)
        rec["recommended_action"] = recommendation_for(risk_score, avg_corr)
        out.append(rec)
    return out


def sync_asset_statuses(conn: sqlite3.Connection) -> None:
    assets = conn.execute("SELECT id, condition_score, status FROM assets").fetchall()
    for asset in assets:
        expected = derive_status_from_condition(asset["condition_score"])
        if asset["status"] != expected:
            conn.execute("UPDATE assets SET status = ? WHERE id = ?", (expected, asset["id"]))


def add_service_event(conn: sqlite3.Connection, asset_id: int, event_type: str, details: str) -> None:
    conn.execute(
        """
        INSERT INTO service_history(asset_id, event_time, event_type, details)
        VALUES (?, ?, ?, ?)
        """,
        (asset_id, iso_now(), event_type, details),
    )


def derive_status_from_condition(condition_score: int) -> str:
    if condition_score >= 70:
        return "Operational"
    if condition_score >= 50:
        return "Watchlist"
    return "Critical"


def classify_risk(risk_score: int) -> str:
    if risk_score >= 75:
        return "Critical"
    if risk_score >= 45:
        return "Watch"
    return "Stable"


def recommendation_for(risk_score: int, corrosion_rate: float) -> str:
    if risk_score >= 75 or corrosion_rate > 0.35:
        return "Immediate inspection and maintenance action"
    if risk_score >= 50:
        return "Schedule targeted maintenance within 7 days"
    return "Continue monitoring on normal cycle"


def to_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def to_float(value, default: float) -> float:
    try:
        if isinstance(value, str):
            value = value.strip().replace(",", ".")
        return float(value)
    except (TypeError, ValueError):
        return default


def clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def clamp_float(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def parse_coordinate(value, low: float, high: float, default: float | None):
    try:
        if isinstance(value, str):
            value = value.strip().replace(",", ".")
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    if parsed < low or parsed > high:
        return default
    return parsed


def generate_initial_telemetry(asset_type: str, condition_score: int) -> tuple[float, float, float]:
    kind = (asset_type or "").strip().lower()
    profiles = {
        "pipeline": (82.0, 42.0, 0.14),
        "well": (88.0, 56.0, 0.18),
        "compressor": (96.0, 62.0, 0.16),
        "valve": (75.0, 40.0, 0.12),
        "tank": (68.0, 37.0, 0.10),
        "pump": (84.0, 48.0, 0.15),
    }
    base_pressure, base_temp, base_corr = profiles.get(kind, (80.0, 45.0, 0.14))
    deterioration = (100 - condition_score) / 100.0

    pressure = clamp_float(base_pressure + random.uniform(-5, 8) + deterioration * 22, 30.0, 220.0)
    temperature = clamp_float(base_temp + random.uniform(-3, 7) + deterioration * 24, 5.0, 180.0)
    corrosion = clamp_float(base_corr + random.uniform(-0.03, 0.05) + deterioration * 0.24, 0.01, 1.50)

    return (round(pressure, 2), round(temperature, 2), round(corrosion, 3))


def incident_notice_text(code: str) -> str:
    mapping = {
        "updated": "Incident updated successfully.",
        "invalid_gps": "Invalid GPS coordinates. Use latitude -90..90 and longitude -180..180.",
        "no_change": "No changes detected for this incident.",
        "not_found": "Incident not found.",
    }
    return mapping.get(code, "")


def metric_risk(value: float, warn: float, crit: float) -> float:
    if value <= warn:
        return (value / warn) * 35 if warn > 0 else 0
    if value <= crit:
        return 35 + ((value - warn) / (crit - warn)) * 40
    return min(100, 75 + ((value - crit) / crit) * 50)


def calculate_risk_score(
    pressure: float, temperature: float, corrosion_rate: float, corrosion_delta: float
) -> int:
    p_score = metric_risk(pressure, warn=95.0, crit=120.0)
    t_score = metric_risk(temperature, warn=70.0, crit=85.0)
    c_score = metric_risk(corrosion_rate, warn=0.22, crit=0.35)
    trend_bonus = 15 if corrosion_delta > 0.12 else 8 if corrosion_delta > 0.06 else 0
    return min(100, int(p_score * 0.34 + t_score * 0.31 + c_score * 0.35 + trend_bonus))


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utc_now().isoformat(timespec="seconds")


def today_iso() -> str:
    return utc_now().date().isoformat()


def allowed_upload(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def with_photo_urls(rows) -> list[dict]:
    items = []
    for row in rows:
        item = dict(row)
        photo_name = extract_filename(item.get("photo_path"))
        item["photo_url"] = url_for("uploaded_file", filename=photo_name) if photo_name else None
        items.append(item)
    return items


def extract_filename(photo_path: str | None) -> str | None:
    if not photo_path:
        return None
    return Path(photo_path).name


def cleanup_orphan_photo(conn: sqlite3.Connection, photo_path: str) -> None:
    if not photo_path:
        return
    refs = conn.execute(
        """
        SELECT (
            (SELECT COUNT(*) FROM incidents WHERE photo_path = ?) +
            (SELECT COUNT(*) FROM inspections WHERE photo_path = ?)
        ) AS c
        """,
        (photo_path, photo_path),
    ).fetchone()["c"]
    if refs == 0:
        delete_photo_file(photo_path)


def delete_photo_file(photo_path: str) -> None:
    filename = extract_filename(photo_path)
    if not filename:
        return
    candidate = (UPLOAD_DIR / filename).resolve()
    try:
        if candidate.parent != UPLOAD_DIR.resolve():
            return
        if candidate.exists():
            candidate.unlink()
    except OSError:
        pass


if __name__ == "__main__":
    app = create_app()
    app.run(host="0.0.0.0", debug=True, port=int(os.environ.get("PORT", 5000)))
