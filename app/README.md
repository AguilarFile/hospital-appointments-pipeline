# Dashboard

A Streamlit app with two pages:

- **Appointment insights**: appointments per week by status, no-show rate by clinic, and how far ahead each type of visit is booked. It reads only the `HOSPITAL.MARTS` star schema.
- **Pipeline health**: when data was last loaded, the result of each Task run in the last 24 hours, and the row count of every table.

All data is fully synthetic (see [`data/`](../data/)).

## Run it locally

1. Run the SQL in [`snowflake/`](../snowflake/) in number order, including `pipeline/06_table_status.sql`. That file adds the view the health page reads. It shows row counts and load times without giving the app access to the raw rows.
2. Copy [`.streamlit/secrets.toml.example`](../.streamlit/secrets.toml.example) to `.streamlit/secrets.toml` at the repo root, and fill in the same account, user and key file as in your `~/.snowflake/connections.toml` (see [`ingestion/README.md`](../ingestion/README.md)). This file is ignored by git.
3. Install and start:

```bash
pip install -r app/requirements.txt
streamlit run app/streamlit_app.py
```

For now the app signs in with your own user and the `SYSADMIN` role. Do not deploy it publicly yet: a dedicated read-only user and masking come with the security step.

## How it keeps cost down

Every query is cached for a few minutes (10 for insights, 2 for pipeline health), so repeat visits and filter changes you have already made do not wake the warehouse. When the warehouse does wake up, it is the X-Small one, and it suspends itself after 60 seconds.

## Files

| File | What it does |
|---|---|
| `streamlit_app.py` | entry point; sets up the two pages |
| `pages/insights.py`, `pages/pipeline_health.py` | page layout |
| `warehouse.py` | every SQL query the app runs, with caching |
| `charts.py` | the Altair charts and their colors |
