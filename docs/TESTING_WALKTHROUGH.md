# Testing Walkthrough (Group-Friendly)

Use this checklist exactly during rehearsal and on submission day.

## 1) Start from project folder

Open terminal in:

```text
c:\Users\McLanor Jeff\Desktop\Petro
```

## 2) Install dependencies

```bash
python -m pip install -r requirements.txt
```

Expected: installation finishes without error.

## 3) Run automated tests

```bash
python -m unittest discover -s tests -v
```

Expected:

1. 5 tests are executed
2. Final line shows `OK`

## 4) Start the application

```bash
python app.py
```

Expected: terminal shows Flask server running on port `5000`.

## 5) Open the app in browser

Go to:

```text
http://127.0.0.1:5000
```

Expected: dashboard loads with KPIs and data tables.

## 6) Manual demo test script

1. Click `Simulate Sensor Cycle` 2-3 times.
2. Verify alerts section updates.
3. Add one new asset.
4. Add asset normally; the system now auto-detects initial telemetry (pressure, temperature, corrosion).
5. Submit one inspection entry with an image.
6. Submit one incident with GPS and an image.
7. Create one maintenance task.
8. Mark one maintenance task as done.
9. Confirm KPI and list updates.
10. Confirm uploaded images appear in `Incident Reports` and `Recent Inspections`.
11. In `Asset CRUD (Update / Delete)`, update one asset and verify status auto-changes from condition score.
12. In `Incident Reports`, use `Fix GPS / Update` to correct latitude/longitude and verify updated values.
13. Upload one inspection/incident photo, then click `Delete Photo` and verify image disappears from the card.
14. In `Real-Time Telemetry Risk`, verify very high pressure/temp/corrosion readings produce `Critical` risk band.
15. In `Student Contributors (Evidence)` at the bottom, add all student members and verify records remain visible after refresh.

## 7) API check (optional but useful in viva)

Read feed:

```bash
curl http://127.0.0.1:5000/api/dashboard
```

Push high-risk reading:

```bash
curl -X POST http://127.0.0.1:5000/api/readings -H "Content-Type: application/json" -d "{\"asset_id\":1,\"pressure\":140,\"temperature\":96,\"corrosion_rate\":0.48}"
```

Expected: high-risk alert appears on dashboard.

## 8) Common mistakes and quick fixes

1. If browser page does not load: confirm `python app.py` is still running.
2. If tests show `Ran 0 tests`: use the exact discover command from step 3.
3. If port 5000 is busy: run `set PORT=5001` then `python app.py`, open `http://127.0.0.1:5001`.
