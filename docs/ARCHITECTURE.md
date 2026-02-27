# Architecture Diagram

## System Context

```mermaid
flowchart LR
    U[Field Engineer / Technician] -->|Web Browser| W[Flask Web App]
    W --> R[Routing Layer]
    R --> S[Service Logic\nAlert Engine + Simulation]
    S --> D[(SQLite Database)]
    R --> F[File Upload Handler]
    F --> FS[(Local Uploads Folder)]
    R --> API[REST API Endpoints]
```

## Container-Level Architecture

```mermaid
flowchart TB
    subgraph Client
        B[Dashboard UI\nHTML + CSS]
    end

    subgraph Server["Flask Application (app.py)"]
        RT[Routes / Controllers]
        LG[Business Logic]
        AL[Predictive Alert Evaluator]
        SM[Sensor Simulation]
        DBM[SQLite Access Layer]
    end

    subgraph Data
        SQL[(petrocare.db)]
        UP[(app/uploads)]
    end

    B --> RT
    RT --> LG
    LG --> AL
    LG --> SM
    LG --> DBM
    DBM --> SQL
    RT --> UP
```

## Data Flow Summary

1. User submits inspection/incident/maintenance from dashboard forms.
2. Flask route validates and writes transaction to SQLite.
3. Alert engine evaluates latest sensor trends and creates unresolved alerts.
4. Dashboard reload aggregates KPIs and latest operational records.
5. Optional file uploads are stored locally and linked in DB records.

## Why This Design Fits Semester Delivery

- Single-process architecture is easy to run on any lecturer laptop.
- SQLite removes environment complexity while preserving relational modeling.
- Rule-based alerts are transparent and easy to defend during viva.
- Clear split between UI, route handlers, and core logic supports future scaling.
