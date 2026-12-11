# Ingestion

`load.py` copies the CSV files from [`data/`](../data/) into the `HOSPITAL.RAW` tables in Snowflake. It stands in for the tool a hospital would use to move data out of its booking system.

**In production** this step would be done by a managed ingestion tool such as Fivetran or HVR, which reads the source database's change log directly instead of CSV files.

## How it works

1. `PUT` uploads each file to the stage `HOSPITAL.RAW.LANDING`, one folder per table. A stage is a storage area inside Snowflake that holds files before they are loaded.
2. `COPY INTO` reads the staged files into `PATIENTS`, `CLINICS`, `PROVIDERS` and `APPOINTMENTS`, matching CSV headers to column names.
3. Every row also gets `_SOURCE_FILE` (the file it came from) and `_LOADED_AT` (when the load started).

`pending_bookings.csv` is not loaded. It is internal to the data scripts.

**It is safe to run again.** `PUT` skips files already on the stage, and Snowflake remembers which files `COPY INTO` has loaded and skips them too. A second run with no new files loads 0 rows. After each `simulate_changes.py` run, only the new daily files are loaded.

Snowflake keeps that load history for 64 days, which is enough for this project.

## Before the first run

### 1. Create the Snowflake objects

Run the files in [`snowflake/setup/`](../snowflake/setup/) in number order, in a Snowsight worksheet. They create the warehouse, the resource monitor, the `HOSPITAL` database and the raw tables and stage.

### 2. Sign in with a key pair

Snowflake blocks or adds MFA prompts to password sign-ins from scripts, so the loader signs in with a key pair: a private key that stays on your machine and a public key saved on your Snowflake user.

```bash
mkdir -p ~/.snowflake/keys
openssl genrsa 2048 | openssl pkcs8 -topk8 -nocrypt -out ~/.snowflake/keys/snowflake_key.p8
openssl rsa -in ~/.snowflake/keys/snowflake_key.p8 -pubout -out ~/.snowflake/keys/snowflake_key.pub
chmod 600 ~/.snowflake/keys/snowflake_key.p8
grep -v PUBLIC ~/.snowflake/keys/snowflake_key.pub | tr -d '\n'; echo
```

Copy the printed key and run this in Snowsight:

```sql
ALTER USER "<your user name>" SET RSA_PUBLIC_KEY = '<printed key>';
```

### 3. Add the connection

Copy [`connections.toml.example`](connections.toml.example) to `~/.snowflake/connections.toml`, fill in your account and user, then make it private to you (the connector refuses to read it otherwise):

```bash
chmod 600 ~/.snowflake/connections.toml
```

The file lives outside the repo, so credentials are never committed. The loader runs as `SYSADMIN` until a dedicated loader role exists.

### 4. Install the connector

```bash
pip install -r ingestion/requirements.txt
```

## Run it

```bash
python ingestion/load.py
```

| Option | Default | Meaning |
|---|---|---|
| `--source` | `data/output` | folder with the CSV files |
| `--connection` | `default` | connection name in `~/.snowflake/connections.toml` |
| `--reset` | off | empty the stage and the raw tables before loading |

Use `--reset` after `data/generate.py` starts the data over. The new files reuse the old file names, so without it old and new data would mix.
