# Viva Q&A Sheet

## Problem and Motivation

1. **Q: What problem does PetroCare Monitor solve?**  
   **A:** It addresses aging petroleum infrastructure by digitizing asset tracking, inspections, incident reporting, and predictive alerts to reduce unplanned failures.

2. **Q: Why choose this domain?**  
   **A:** Oil and gas assets are safety-critical and expensive to maintain; proactive monitoring produces high operational and safety value.

## Architecture and Design

3. **Q: Why Flask + SQLite?**  
   **A:** For semester delivery, this stack is stable, lightweight, easy to deploy, and good for demonstrating full-stack concepts quickly.

4. **Q: How is your system modular?**  
   **A:** Routes handle HTTP interactions, business logic handles simulation and alert evaluation, and SQLite stores persistent operational data.

5. **Q: Is this scalable?**  
   **A:** The current MVP is single-node. It can be scaled by moving to PostgreSQL, adding background workers, and separating API and UI services.

## Data and Logic

6. **Q: How are predictive alerts generated?**  
   **A:** Rule-based checks evaluate recent averages for pressure, temperature, and corrosion, plus rate-of-change for corrosion escalation.

7. **Q: Why rule-based instead of machine learning?**  
   **A:** Rules are transparent and explainable for initial deployment. ML can be added later once enough historical data is available.

8. **Q: What entities are core to your data model?**  
   **A:** Assets, sensor readings, alerts, inspections, incidents, and maintenance tasks.

## Testing and Validation

9. **Q: How did you verify the system?**  
   **A:** Through manual functional test cases plus automated unit/integration tests using Flask test client and isolated temporary databases.

10. **Q: Which workflows are tested automatically?**  
    **A:** Dashboard/API availability, asset creation, task creation/completion, incident + inspection submission, and alert generation.

## Risk and Future Work

11. **Q: What are current limitations?**  
    **A:** Sensor stream is simulated, auth/roles are not implemented, and deployment is local.

12. **Q: What would you build next?**  
    **A:** IoT ingestion, GIS map view, role-based access control, and failure probability ML model.

## Team Delivery

13. **Q: How can multiple students contribute?**  
    **A:** Split by modules: UI/UX, API/business logic, testing/documentation, and demo/report preparation.

14. **Q: How do you demo this in under 5 minutes?**  
    **A:** Show dashboard, simulate readings, trigger and resolve alert, submit incident, create and complete maintenance task, then show updated KPIs.
