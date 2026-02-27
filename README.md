# PetroCare Monitor

PetroCare Monitor is a web application for managing aging petroleum infrastructure.
It combines asset tracking, telemetry monitoring, predictive alerts, inspection logs, incident reporting, maintenance workflows, and team evidence records in one dashboard.

Live demo: `https://petrocare-monitor.vercel.app`

## Why This Project

Petroleum assets (wells, pipelines, valves, compressors) degrade over time due to corrosion, mechanical fatigue, erosion, and maintenance gaps.
This project demonstrates a practical digital workflow for proactive maintenance:

`Monitor -> Alert -> Inspect -> Report -> Maintain -> Resolve -> Re-monitor`

## Key Features

1. Asset lifecycle management (Create, Read, Update, Delete)
2. Auto-initial telemetry generation when adding a new asset
3. Predictive alerts from sensor thresholds and trend checks
4. Alert resolution workflow with service-history traceability
5. Inspection logging with optional photo upload/delete
6. Incident reporting with GPS validation and correction workflow
7. Maintenance scheduling and completion tracking
8. Real-time risk panel (pressure, temperature, corrosion, risk band)
9. Student contributors evidence section (persistent project ownership records)
10. Mobile-responsive interface with section jump navigation

## Tech Stack

- Backend: Python + Flask
- Database: SQLite (local) / ephemeral on Vercel unless external DB is configured
- Frontend: Jinja templates + CSS
- Tests: `unittest` + Flask test client
- Deployment: Vercel (`@vercel/python`)

## Project Structure

```text
Petro/
  api/
    index.py
  app/
    static/
      style.css
      og-petrocare.jpg
    templates/
      dashboard.html
    uploads/
      .keep
  docs/
    ARCHITECTURE.md
    ERD.md
    TEST_CASES.md
    TESTING_WALKTHROUGH.md
    VIVA_QA.md
  tests/
    test_app.py
  app.py
  requirements.txt
  vercel.json
  .vercelignore
  .gitignore
```

## Core Data Model

Primary tables:

1. `assets`
2. `sensor_readings`
3. `alerts`
4. `inspections`
5. `incidents`
6. `maintenance_tasks`
7. `service_history`
8. `students`

Entity relationship details are documented in:
`docs/ERD.md`

## API and Routes

Main pages:

- `GET /` -> dashboard

Operations:

- `POST /assets` -> create asset
- `POST /assets/<id>/update` -> update asset
- `POST /assets/<id>/delete` -> delete asset
- `POST /inspections` -> create inspection
- `POST /inspections/<id>/photo/delete` -> remove inspection photo
- `POST /incidents` -> create incident
- `POST /incidents/<id>/update` -> fix GPS/update incident
- `POST /incidents/<id>/delete` -> delete incident
- `POST /incidents/<id>/photo/delete` -> remove incident photo
- `POST /maintenance` -> create maintenance task
- `POST /maintenance/<id>/complete` -> complete task
- `POST /alerts/<id>/resolve` -> resolve alert
- `POST /simulate` -> simulate telemetry cycle
- `POST /students` -> add student contributor
- `POST /students/<id>/update` -> update student contributor
- `POST /students/<id>/delete` -> delete student contributor

API:

- `GET /api/dashboard` -> latest telemetry feed
- `POST /api/readings` -> ingest telemetry

## Local Setup

```bash
python -m pip install -r requirements.txt
python app.py
```

Open:

```text
http://127.0.0.1:5000
```

LAN/mobile access:

```text
http://<your-local-ip>:5000
```

## Testing

Run automated tests:

```bash
python -m unittest discover -s tests -v
```

Current automated coverage includes:

1. Dashboard/API availability
2. Asset creation flow
3. Maintenance create/complete flow
4. Incident and inspection submission
5. Predictive alert generation and dedup behavior
6. Student contributor CRUD

Manual walkthrough:

- `docs/TESTING_WALKTHROUGH.md`

## Deployment (Vercel)

This repo is configured for Vercel with:

- `vercel.json`
- `api/index.py`

Deploy command:

```bash
npx vercel --prod
```

## Important Deployment Note

On Vercel, local SQLite and local uploads run from ephemeral storage (`/tmp`) unless external persistent services are configured.

For permanent production persistence:

1. Move DB to managed Postgres (Neon/Supabase/etc.)
2. Move file uploads to object storage (Cloudinary/S3/etc.)

## Submission Pack

For semester defense and report:

- Architecture: `docs/ARCHITECTURE.md`
- ERD: `docs/ERD.md`
- Test cases: `docs/TEST_CASES.md`
- Viva prep: `docs/VIVA_QA.md`
- Demo test flow: `docs/TESTING_WALKTHROUGH.md`

## Repository Description (Suggested)

`PetroCare Monitor: a Flask-based petroleum infrastructure management platform with predictive alerts, telemetry risk scoring, incident/inspection workflows, maintenance tracking, and student contribution evidence records.`
