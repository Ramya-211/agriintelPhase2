# Database design (MySQL 8)

Migrations live in `backend/app/db/migrations/` and are applied with `python -m app.db.migrate` (forward-only, checksummed; editing an applied migration is rejected).

```
users 1─1 farm_profiles 1─* alerts          alerts *─0..1 analysis_runs / weather_records
  │            │
  │            ├─* weather_records
  │            ├─* farm_health_snapshots
  │            └─* analysis_runs 1─1 crop_analyses | yield_predictions | fertilizer_analyses
  │                      └─ *─0..1 model_metadata
  └─* chat_conversations 1─* chat_messages
knowledge_documents 1─* knowledge_chunks        reference_crop_yield (cleaned dataset, reference only)
intelligence_history = VIEW over analysis_runs
```

Design decisions
- **One header for every ML run** (`analysis_runs`) keeps inputs, output, explanation and model reference together, so History can reopen any analysis exactly as it was. Typed detail tables keep key results queryable and CHECK-constrained.
- **`intelligence_history` is a view**, so history can never drift from the runs it describes.
- **One open alert per rule key**: a generated `open_key` column is NULL once an alert is resolved, so the unique index constrains only open alerts and a condition can re-fire later.
- **`is_demo`** on users, runs and alerts keeps demonstration records distinguishable from real output.
- **Ownership is enforced in SQL** (`WHERE ... AND user_id = %s`), so another user's record looks the same as a missing one.
- User-supplied values are always bound parameters. The only dynamic SQL fragments (column lists, ORDER BY) come from whitelists in code.
- Timestamps are UTC; the pool pins the session time zone to +00:00.
