import argparse
import csv
import hashlib
import random
import shutil
import subprocess
import tempfile
import urllib.request
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from scheduling import (
    CLINICS_CSV,
    DAILY_CANCELLATION_RATE,
    OUTPUT_DIR,
    PATIENTS_CSV,
    PENDING_BOOKINGS_CSV,
    PROVIDERS_CSV,
    Appointment,
    AppointmentStatus,
    Clinic,
    Patient,
    Provider,
    appointment_log_path,
    random_moment,
    write_csv,
)

SYNTHEA_VERSION = "4.0.0"
SYNTHEA_URL = (
    f"https://github.com/synthetichealth/synthea/releases/download/v{SYNTHEA_VERSION}"
    "/synthea-with-dependencies.jar"
)
SYNTHEA_SHA256 = "ed43c20ad40ba5c3bc724503a5af032715fe3c491620b766148e7c2361e6ecc1"
CACHE_DIR = Path(__file__).resolve().parent / ".cache"
SYNTHEA_JAR = CACHE_DIR / f"synthea-{SYNTHEA_VERSION}.jar"
BOOKING_LEAD_DAYS = {
    "wellness": (14, 90),
    "outpatient": (3, 45),
    "ambulatory": (1, 30),
    "virtual": (0, 14),
}
MAX_BOOKING_LEAD = timedelta(days=max(longest for _, longest in BOOKING_LEAD_DAYS.values()))


def main() -> None:
    args = parse_args()
    today = datetime.now(UTC).date()
    as_of = today - timedelta(days=args.days)
    if shutil.which("java") is None:
        raise SystemExit("Java 17 or newer is needed to run Synthea, and `java` is not on PATH.")
    with tempfile.TemporaryDirectory() as workdir:
        synthea_csv = run_synthea(
            jar=ensure_synthea_jar(),
            workdir=Path(workdir),
            population=args.patients,
            seed=args.seed,
            state=args.state,
            as_of=as_of,
            end=today + MAX_BOOKING_LEAD,
            history_years=args.history_years,
        )
        export(synthea_csv, as_of, args.history_years, random.Random(args.seed))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate synthetic patients, clinics, providers and appointments with Synthea."
    )
    parser.add_argument("--patients", type=int, default=1000, help="living patients to simulate")
    parser.add_argument("--seed", type=int, default=42, help="random seed, for repeatable output")
    parser.add_argument("--state", default="Massachusetts", help="US state to place patients in")
    parser.add_argument(
        "--days",
        type=int,
        default=30,
        help="how many days before today the initial snapshot is taken; "
        "this is also how many daily batches simulate_changes.py can make",
    )
    parser.add_argument(
        "--history-years", type=int, default=2, help="years of past appointments to keep"
    )
    return parser.parse_args()


def ensure_synthea_jar() -> Path:
    if SYNTHEA_JAR.exists() and sha256(SYNTHEA_JAR) == SYNTHEA_SHA256:
        return SYNTHEA_JAR
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    partial = SYNTHEA_JAR.with_suffix(".part")
    print(f"Downloading Synthea {SYNTHEA_VERSION} (about 200 MB)...")
    with urllib.request.urlopen(SYNTHEA_URL) as response, partial.open("wb") as file:
        shutil.copyfileobj(response, file)
    if (digest := sha256(partial)) != SYNTHEA_SHA256:
        partial.unlink()
        raise SystemExit(f"Synthea download has SHA-256 {digest}, expected {SYNTHEA_SHA256}.")
    partial.rename(SYNTHEA_JAR)
    return SYNTHEA_JAR


def run_synthea(
    *,
    jar: Path,
    workdir: Path,
    population: int,
    seed: int,
    state: str,
    as_of: date,
    end: date,
    history_years: int,
) -> Path:
    print(f"Running Synthea for {population} patients (a few minutes)...")
    subprocess.run(
        [
            "java",
            "-jar",
            str(jar),
            "-p",
            str(population),
            "-s",
            str(seed),
            "-cs",
            str(seed),
            "-r",
            f"{as_of:%Y%m%d}",
            "-e",
            f"{end:%Y%m%d}",
            f"--exporter.baseDirectory={workdir}",
            f"--exporter.years_of_history={history_years + 1}",
            "--exporter.csv.export=true",
            "--exporter.fhir.export=false",
            "--exporter.hospital.fhir.export=false",
            "--exporter.practitioner.fhir.export=false",
            "--generate.append_numbers_to_person_names=false",
            state,
        ],
        cwd=workdir,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    return workdir / "csv"


def export(synthea_csv: Path, as_of: date, history_years: int, rng: random.Random) -> None:
    cutoff = datetime.combine(as_of + timedelta(days=1), time(), UTC)
    history_start = cutoff - timedelta(days=365 * history_years)
    patients = {
        patient.patient_id: hide_future_death(patient, as_of)
        for patient in map(to_patient, read_synthea(synthea_csv / "patients.csv"))
        if patient.birth_date <= as_of
    }
    appointments = [
        book(encounter, rng)
        for encounter in sorted(read_synthea(synthea_csv / "encounters.csv"), key=lambda row: row["Id"])
        if encounter["ENCOUNTERCLASS"] in BOOKING_LEAD_DAYS
        and encounter["PATIENT"] in patients
        and datetime.fromisoformat(encounter["START"]) >= history_start
    ]
    snapshot = [settle(appointment, cutoff, rng) for appointment in appointments if appointment.booked_at < cutoff]
    pending = sorted(
        (appointment for appointment in appointments if appointment.booked_at >= cutoff),
        key=lambda appointment: appointment.booked_at,
    )
    provider_ids = {appointment.provider_id for appointment in appointments}
    providers = [
        provider
        for provider in map(to_provider, read_synthea(synthea_csv / "providers.csv"))
        if provider.provider_id in provider_ids
    ]
    clinic_ids = {appointment.clinic_id for appointment in appointments} | {
        provider.clinic_id for provider in providers
    }
    clinics = [
        clinic
        for clinic in map(to_clinic, read_synthea(synthea_csv / "organizations.csv"))
        if clinic.clinic_id in clinic_ids
    ]

    shutil.rmtree(OUTPUT_DIR, ignore_errors=True)
    write_csv(PATIENTS_CSV, Patient, sorted(patients.values(), key=lambda patient: patient.patient_id))
    write_csv(CLINICS_CSV, Clinic, sorted(clinics, key=lambda clinic: clinic.clinic_id))
    write_csv(PROVIDERS_CSV, Provider, sorted(providers, key=lambda provider: provider.provider_id))
    write_csv(appointment_log_path(as_of), Appointment, sorted(snapshot, key=lambda appointment: appointment.updated_at))
    write_csv(PENDING_BOOKINGS_CSV, Appointment, pending)
    print(
        f"Snapshot as of {as_of}: {len(patients)} patients, {len(clinics)} clinics, "
        f"{len(providers)} providers, {len(snapshot)} appointments, "
        f"{len(pending)} bookings waiting for later batches. Output is in {OUTPUT_DIR}."
    )


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def read_synthea(path: Path) -> Iterator[dict[str, str]]:
    with path.open(newline="") as file:
        yield from csv.DictReader(file)


def to_patient(row: dict[str, str]) -> Patient:
    return Patient(
        patient_id=row["Id"],
        first_name=row["FIRST"],
        last_name=row["LAST"],
        birth_date=date.fromisoformat(row["BIRTHDATE"]),
        death_date=date.fromisoformat(row["DEATHDATE"]) if row["DEATHDATE"] else None,
        gender=row["GENDER"],
        race=row["RACE"],
        ethnicity=row["ETHNICITY"],
        city=row["CITY"],
        state=row["STATE"],
        zip_code=row["ZIP"],
    )


def hide_future_death(patient: Patient, as_of: date) -> Patient:
    if patient.death_date and patient.death_date > as_of:
        return replace(patient, death_date=None)
    return patient


def book(encounter: dict[str, str], rng: random.Random) -> Appointment:
    scheduled_at = datetime.fromisoformat(encounter["START"])
    ends_at = datetime.fromisoformat(encounter["STOP"])
    shortest, longest = BOOKING_LEAD_DAYS[encounter["ENCOUNTERCLASS"]]
    booked_at = scheduled_at - timedelta(hours=rng.randint(max(1, shortest * 24), longest * 24))
    return Appointment(
        appointment_id=encounter["Id"],
        patient_id=encounter["PATIENT"],
        clinic_id=encounter["ORGANIZATION"],
        provider_id=encounter["PROVIDER"],
        appointment_type=encounter["ENCOUNTERCLASS"],
        visit_description=encounter["DESCRIPTION"],
        booked_at=booked_at,
        scheduled_at=scheduled_at,
        duration_minutes=max(1, round((ends_at - scheduled_at).total_seconds() / 60)),
        status=AppointmentStatus.SCHEDULED,
        updated_at=booked_at,
    )


def settle(appointment: Appointment, cutoff: datetime, rng: random.Random) -> Appointment:
    open_until = min(appointment.scheduled_at, cutoff)
    open_days = (open_until - appointment.booked_at).total_seconds() / 86400
    if rng.random() < 1 - (1 - DAILY_CANCELLATION_RATE) ** open_days:
        return appointment.cancel(random_moment(rng, appointment.booked_at, open_until))
    if appointment.scheduled_at >= cutoff:
        return appointment
    attended = appointment.attend()
    return attended if attended.updated_at < cutoff else appointment


def to_provider(row: dict[str, str]) -> Provider:
    return Provider(
        provider_id=row["Id"],
        clinic_id=row["ORGANIZATION"],
        name=row["NAME"],
        gender=row["GENDER"],
        specialty=row["SPECIALITY"],
    )


def to_clinic(row: dict[str, str]) -> Clinic:
    return Clinic(
        clinic_id=row["Id"],
        name=row["NAME"],
        address=row["ADDRESS"],
        city=row["CITY"],
        state=row["STATE"],
        zip_code=row["ZIP"],
        latitude=float(row["LAT"]),
        longitude=float(row["LON"]),
    )


if __name__ == "__main__":
    main()
