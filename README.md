# Hospital appointments pipeline

A small data pipeline on Snowflake for hospital appointments, with a public dashboard. New bookings, visits, no-shows, cancellations and reschedules arrive as daily files. Snowflake Streams and Tasks turn them into a full history of every appointment and a star schema, and a Streamlit app reads from it.

All data is **fully synthetic**, made with [Synthea](https://github.com/synthetichealth/synthea). No real patient or health record is used.

**Live app:** https://hospital-appointments-pipeline-4umvzdqhrymkzy8kimmqxc.streamlit.app/

## What it shows

- **Change capture with Streams and Tasks.** Streams track new rows in the raw tables. A chain of Tasks processes them every 5 minutes and skips the run when nothing is new.
- **Appointment history (SCD Type 2).** Every version of an appointment is kept, with `VALID_FROM`, `VALID_TO` and `IS_CURRENT`, so a reschedule or cancellation never overwrites the past.
- **Star schema.** A fact table of appointments with date, patient, clinic and provider dimensions.
- **Least-privilege app access.** The dashboard signs in as a read-only service user that can see the star schema and nothing else.
- **Cost controls.** An X-Small warehouse that suspends after 60 seconds, a monthly credit cap, and cached dashboard queries.

## How the data flows

```mermaid
flowchart LR
    synthea[Synthea] --> generate["data/generate.py<br/>data/simulate_changes.py"]
    generate -->|daily CSV files| load[ingestion/load.py]
    load --> raw[(RAW)]
    raw --> streams[Streams]
    streams --> refresh[REFRESH_CLEAN]
    subgraph tasks [Task chain, every 5 minutes]
        refresh --> history[BUILD_APPOINTMENT_HISTORY]
        history --> marts[BUILD_MARTS]
    end
    refresh --> clean[(CLEAN)]
    history --> clean
    marts --> star[(MARTS)]
    star --> app[Streamlit dashboard]
```

| Layer | What it holds |
|---|---|
| `RAW` | Files loaded as they are, plus `_SOURCE_FILE` and `_LOADED_AT`. Appointments are a change log: each row is one version of one appointment. |
| `CLEAN` | Tidied patients, clinics and providers, and `APPOINTMENT_HISTORY`, which keeps every version of each appointment. The `APPOINTMENTS` view shows only the current version. |
| `MARTS` | `FACT_APPOINTMENTS` (status, no-show flag, lead time, reschedule count) and `DIM_PATIENT`, `DIM_CLINIC`, `DIM_PROVIDER`, `DIM_DATE`. Rebuilt in full on each run. |
| `PIPELINE` | The Streams, the Tasks, and the `TABLE_STATUS` view the dashboard uses for row counts and load times. |

The three Tasks run one after another:

1. `REFRESH_CLEAN` runs every 5 minutes, but only when a Stream has new rows. It merges patients, clinics and providers into `CLEAN`.
2. `BUILD_APPOINTMENT_HISTORY` adds the new appointment versions to the history and closes the old ones.
3. `BUILD_MARTS` rebuilds the star schema.

## The dashboard

- **Appointment insights:** appointments per week by status, no-show rate by clinic, and how far ahead each type of visit is booked. You can filter by date and appointment type.
- **Pipeline health:** when data was last loaded, the result of each Task run in the last 24 hours, and the row count of every table.

![Appointment insights page: filters, headline numbers, and weekly appointments by status](docs/screenshots/appointment-insights.png)

![Pipeline health page: last load, last pipeline run, failed runs, and recent Task runs](docs/screenshots/pipeline-health.png)

## Repo layout

| Folder | Contents |
|---|---|
| [`data/`](data/) | Scripts that make the synthetic data and one day of changes at a time |
| [`ingestion/`](ingestion/) | Python loader that copies the CSV files into `RAW` |
| [`snowflake/setup/`](snowflake/setup/) | Warehouse, resource monitor, database, schemas, raw tables |
| [`snowflake/security/`](snowflake/security/) | Task privileges, and the app's role and user |
| [`snowflake/pipeline/`](snowflake/pipeline/) | Streams, clean tables, star schema, Tasks, a reschedule test, the status view |
| [`app/`](app/) | Streamlit dashboard |
| [`docs/`](docs/) | Screenshots |

Each folder has its own README with the details.

## Run it yourself

You need a Snowflake account, Python 3.14, and Java 17 or newer (for Synthea).

1. **Make the data.** See [`data/README.md`](data/README.md).

   ```bash
   python data/generate.py
   python data/simulate_changes.py --count 30
   ```

2. **Create the Snowflake objects.** Run [`snowflake/setup/`](snowflake/setup/) in number order in a Snowsight worksheet.
3. **Load the raw data.** Set up a key pair and connection as in [`ingestion/README.md`](ingestion/README.md), then:

   ```bash
   pip install -r ingestion/requirements.txt
   python ingestion/load.py
   ```

4. **Build the pipeline.** Run [`snowflake/security/01_task_privileges.sql`](snowflake/security/01_task_privileges.sql), then [`snowflake/pipeline/`](snowflake/pipeline/) in number order. `04_tasks.sql` turns the Tasks on and runs them once. `05_test_reschedule.sql` is a test: it moves one appointment by a week and checks that a new history row appears and the old one is closed.
5. **Create the app user.** Run [`snowflake/security/02_app_reader.sql`](snowflake/security/02_app_reader.sql). It needs the view from `pipeline/06_table_status.sql`.
6. **Start the dashboard.** Follow [`app/README.md`](app/README.md) to give the app user a key, then:

   ```bash
   pip install -r app/requirements.txt
   streamlit run app/streamlit_app.py
   ```

To add another day of data, run `simulate_changes.py` and `load.py` again. The Tasks pick it up within 5 minutes.

## Security

- **No credentials in the repo.** The loader reads `~/.snowflake/connections.toml`, and the app reads `.streamlit/secrets.toml` locally or Streamlit's secrets store online. Both sign in with key pairs, not passwords.
- **The app gets only what it needs.** It signs in as `STREAMLIT_APP`, a service user with the `PIPELINE_ANALYST` role. That role can read the `MARTS` tables, the `TABLE_STATUS` view and the Task run history. It cannot see `RAW` or `CLEAN` or change anything, and its queries stop after 60 seconds.
- **Personal fields are trimmed early.** The data scripts drop Synthea's social security, driver's license and passport numbers before anything is loaded. The dashboard never shows patient names or birth dates.

## Cost controls

- One X-Small warehouse with `AUTO_SUSPEND = 60` and `AUTO_RESUME = TRUE`.
- A resource monitor with a 10-credit monthly cap. It sends a warning at 75% and suspends the warehouse at 100%.
- The first Task checks the Streams before it starts, so runs with no new data do not use the warehouse.
- Dashboard queries are cached (10 minutes for insights, 2 for pipeline health), so repeat visits do not wake the warehouse.

## What I'd do in production

- **Loading:** a managed tool such as Fivetran or HVR, reading the booking system's change log directly instead of CSV files.
- **Scheduling:** Airflow or Control-M to run loads and Tasks together, with retries and alerts. Failures would open a ServiceNow ticket.
- **Data quality:** checks after each run for missing required values, duplicate appointment IDs, late data and orphan keys, with results saved to a table. A monitoring tool such as Monte Carlo would add alerts on top.
- **Masking:** masking policies on patient name and birth date, so only approved roles see the real values. They need Snowflake's Enterprise edition, and this project runs on Standard.
- **Roles:** a full hierarchy of admin, engineer and analyst roles, and a dedicated loader role in place of `SYSADMIN`. Access would be audited through `ACCESS_HISTORY`.
- **Transformations:** dbt for the SQL models, with tests and CI/CD.
