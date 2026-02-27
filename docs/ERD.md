# Entity Relationship Diagram (ERD)

```mermaid
erDiagram
    ASSETS ||--o{ SENSOR_READINGS : has
    ASSETS ||--o{ ALERTS : generates
    ASSETS ||--o{ INSPECTIONS : undergoes
    ASSETS ||--o{ INCIDENTS : experiences
    ASSETS ||--o{ MAINTENANCE_TASKS : requires

    ASSETS {
        int id PK
        string name
        string type
        string location
        int installed_year
        int condition_score
        string status
        string last_service_date
    }

    SENSOR_READINGS {
        int id PK
        int asset_id FK
        string timestamp
        float pressure
        float temperature
        float corrosion_rate
    }

    ALERTS {
        int id PK
        int asset_id FK
        string created_at
        string level
        string message
        int resolved
    }

    INSPECTIONS {
        int id PK
        int asset_id FK
        string inspector
        string inspected_at
        string notes
        string damage_tag
        string photo_path
    }

    INCIDENTS {
        int id PK
        int asset_id FK
        string reported_at
        string reporter
        float gps_lat
        float gps_lng
        string severity
        string description
        string status
        string photo_path
    }

    MAINTENANCE_TASKS {
        int id PK
        int asset_id FK
        string title
        string due_date
        string priority
        string status
        string notes
        string completed_at
    }
```

## Relationship Notes

1. `assets` is the parent table and anchors all operational records.
2. `sensor_readings` stores time-series operational telemetry per asset.
3. `alerts` are derived records from predictive checks on recent readings.
4. `inspections`, `incidents`, and `maintenance_tasks` provide maintenance lifecycle traceability.
