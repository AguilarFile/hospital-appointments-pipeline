# Data

All data in this project is **fully synthetic**. It is made by [Synthea](https://github.com/synthetichealth/synthea), a simulator of fake patients and their medical history. No real patient, provider, or health record is used anywhere. Names, addresses and visits are invented.

The scripts here stand in for a clinic's booking system. They only write CSV files. Loading the files into Snowflake is the job of [`ingestion/`](../ingestion/).

## Requirements

- Python 3.14 or newer (standard library only, nothing to install)
- Java 17 or newer (to run Synthea)

The first run downloads Synthea 4.0.0 (about 200 MB) into `data/.cache/` and checks its SHA-256 hash.

## Make the data

```bash
python data/generate.py
python data/simulate_changes.py --count 30
```

`generate.py` takes about 3 minutes. It simulates 1,000 patients and takes a snapshot of the booking system **30 days ago**. Each run of `simulate_changes.py` then adds one day of activity, moving the clock forward a day at a time until it reaches today. It refuses to go past today.

Run `generate.py` again to start over. It deletes everything in `data/output/` first.

The same seed and the same date always produce the same files. Options:

| Script | Option | Default | Meaning |
|---|---|---|---|
| `generate.py` | `--patients` | 1000 | living patients to simulate |
| | `--seed` | 42 | random seed |
| | `--state` | Massachusetts | US state the patients live in |
| | `--days` | 30 | how far back the snapshot is, which is also how many daily batches you can make |
| | `--history-years` | 2 | years of past appointments to keep |
| `simulate_changes.py` | `--count` | 1 | how many daily batches to write |
| | `--seed` | 42 | random seed |

## Output

```
data/output/
  patients.csv
  clinics.csv
  providers.csv
  appointments/
    appointments_2026-11-11.csv    snapshot (first day)
    appointments_2026-11-12.csv    one file per simulated day
    ...
  pending_bookings.csv             not loaded; see below
```

**`appointments/` is a change log.** Each row is one version of one appointment. When an appointment changes, a new row with the same `appointment_id` and a later `updated_at` is added; old rows are never edited. The row with the latest `updated_at` is the current state. One file can hold two rows for the same appointment, for example a same-day booking and its visit.

| Column | Meaning |
|---|---|
| `appointment_id` | stays the same across all versions |
| `patient_id`, `clinic_id`, `provider_id` | links to the other three files |
| `appointment_type` | `ambulatory`, `outpatient`, `wellness` or `virtual` |
| `visit_description` | what the visit is for |
| `booked_at` | when the appointment was made |
| `scheduled_at` | when it is (or was) meant to happen; changes on a reschedule |
| `duration_minutes` | planned length |
| `status` | `scheduled`, `completed`, `cancelled` or `no_show` |
| `updated_at` | when this version was written |

All times are in UTC.

**Each daily file contains:**

- new bookings made that day
- visits that took place that day, each marked `completed` or `no_show` (about 8% are no-shows)
- future appointments cancelled or moved to another date that day

**`pending_bookings.csv`** holds Synthea visits that had not been booked yet at the time of the snapshot. `simulate_changes.py` takes each day's new bookings from it. It is internal to these scripts and should not be loaded.

## How Synthea visits become appointments

Synthea only records visits that happened. It has no bookings, cancellations, or no-shows. `generate.py` adds them:

- Only visits that are normally booked ahead are kept: ambulatory, outpatient, wellness and virtual. Emergency, urgent care and hospital stays are dropped.
- Each visit gets a booking time before it: 14 to 90 days ahead for wellness visits, 3 to 45 for outpatient, 1 to 30 for ambulatory, and up to 14 for virtual.
- While an appointment is open, it has a small chance each day of being cancelled or rescheduled.
- Whether a patient shows up is decided once per appointment, so it never changes between runs.
- Patient columns are cut down to what the pipeline needs. Synthea's social security, driver's license and passport numbers are dropped.
