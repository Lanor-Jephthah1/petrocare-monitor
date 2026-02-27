# Test Case Sheet

Use this as the formal validation matrix for submission.

## Functional Test Cases

| ID | Module | Scenario | Steps | Expected Result |
|---|---|---|---|---|
| TC-01 | Dashboard | Load home dashboard | Open `http://127.0.0.1:5000/` | Page loads, KPIs visible, no server error |
| TC-02 | Asset Tracking | Add new asset | Fill Add Asset form and submit | Asset appears in Asset Health table |
| TC-03 | Sensor Monitoring | Simulate sensor cycle | Click `Simulate Sensor Cycle` | New readings inserted, data updates |
| TC-04 | Predictive Alerts | Trigger high-risk alert | POST high values to `/api/readings` | New unresolved alert appears in alert feed |
| TC-05 | Alert Workflow | Resolve alert | Click Resolve button on an open alert | Alert removed from active feed |
| TC-06 | Inspection Logging | Add inspection record | Submit inspection form with notes/photo | Inspection saved without crash |
| TC-07 | Incident Reporting | Submit incident | Fill incident form with GPS and severity | Incident appears in incident list |
| TC-08 | Maintenance Scheduler | Create task | Submit maintenance form | Task appears in maintenance table |
| TC-09 | Maintenance Completion | Complete task | Click `Mark Done` on task | Status changes to Completed |
| TC-10 | REST API | Read dashboard feed | GET `/api/dashboard` | JSON array returned with telemetry fields |

## Non-Functional Checks

| ID | Category | Check | Expected Result |
|---|---|---|---|
| NF-01 | Reliability | Restart server and reload dashboard | Seed data persists in `petrocare.db` |
| NF-02 | Usability | Open on laptop and phone width | Layout remains readable and usable |
| NF-03 | Data Integrity | Submit form with required fields | Required DB fields are populated |
| NF-04 | Performance | Trigger 10 sensor simulations | App remains responsive for demo use |

## Automated Tests Included

This repo includes lightweight automated tests in `tests/test_app.py` that cover:

1. Dashboard and API route availability
2. Asset creation workflow
3. Maintenance creation and completion workflow
4. Incident and inspection workflow
5. Predictive alert generation via API readings

Run command:

```bash
python -m unittest -v
```
