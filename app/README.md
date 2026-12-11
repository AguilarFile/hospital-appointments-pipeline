# Dashboard

A Streamlit app with two pages:

- **Appointment insights**: appointments per week by status, no-show rate by clinic, and how far ahead each type of visit is booked. It reads only the `HOSPITAL.MARTS` star schema.
- **Pipeline health**: when data was last loaded, the result of each Task run in the last 24 hours, and the row count of every table.

All data is fully synthetic (see [`data/`](../data/)).

## Run it locally

1. Run the SQL in [`snowflake/`](../snowflake/) in number order, including `pipeline/06_table_status.sql`. That file adds the view the health page reads. It shows row counts and load times without giving the app access to the raw rows.
2. Give the app user its own key. [`security/02_app_reader.sql`](../snowflake/security/02_app_reader.sql) creates `STREAMLIT_APP`, a read-only user with no password. Make a key pair the same way as in [`ingestion/README.md`](../ingestion/README.md), but name it `streamlit_app`, then run in Snowsight:

   ```sql
   USE ROLE USERADMIN;
   ALTER USER STREAMLIT_APP SET RSA_PUBLIC_KEY = '<printed key>';
   ```

3. Copy [`.streamlit/secrets.toml.example`](../.streamlit/secrets.toml.example) to `.streamlit/secrets.toml` at the repo root. Fill in your account and paste the whole private key file (`~/.snowflake/keys/streamlit_app.p8`) between the triple quotes. This file is ignored by git.
4. Install and start:

```bash
pip install -r app/requirements.txt
streamlit run app/streamlit_app.py
```

The app signs in as `STREAMLIT_APP` with the `PIPELINE_ANALYST` role. That role can read the `MARTS` tables, the `TABLE_STATUS` view and the pipeline's run history, and nothing else: no raw or clean tables, no changes, no other roles. Its queries stop after 60 seconds.

Patient names and birth dates in `DIM_PATIENT` are not masked yet. The app never shows them, and the data is fake.

## Put it online

1. Push the repo to GitHub.
2. On [share.streamlit.io](https://share.streamlit.io), create an app from the repo with `app/streamlit_app.py` as the main file. Under advanced settings, pick the newest Python version offered.
3. Paste the contents of your local `.streamlit/secrets.toml` into the Secrets box.
4. Open the public link in a private browser window to check that it works without your sign-in.

To turn the app off in Snowflake, run `ALTER USER STREAMLIT_APP SET DISABLED = TRUE;` as `USERADMIN`. Your own key and the loader keep working.

## How it keeps cost down

Every query is cached for a few minutes (10 for insights, 2 for pipeline health), so repeat visits and filter changes you have already made do not wake the warehouse. When the warehouse does wake up, it is the X-Small one, and it suspends itself after 60 seconds.

## Files

| File | What it does |
|---|---|
| `streamlit_app.py` | entry point; sets up the two pages |
| `pages/insights.py`, `pages/pipeline_health.py` | page layout |
| `warehouse.py` | every SQL query the app runs, with caching |
| `charts.py` | the Altair charts and their colors |
