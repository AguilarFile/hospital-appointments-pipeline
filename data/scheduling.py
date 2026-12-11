import csv
import random
from collections.abc import Iterable
from dataclasses import asdict, dataclass, fields, replace
from datetime import date, datetime, timedelta
from enum import StrEnum, auto
from pathlib import Path
from types import NoneType, UnionType
from typing import get_args

OUTPUT_DIR = Path(__file__).resolve().parent / "output"
APPOINTMENTS_DIR = OUTPUT_DIR / "appointments"
PATIENTS_CSV = OUTPUT_DIR / "patients.csv"
CLINICS_CSV = OUTPUT_DIR / "clinics.csv"
PROVIDERS_CSV = OUTPUT_DIR / "providers.csv"
PENDING_BOOKINGS_CSV = OUTPUT_DIR / "pending_bookings.csv"
APPOINTMENT_LOG_PREFIX = "appointments_"
NO_SHOW_RATE = 0.08
NO_SHOW_MARKED_AFTER = timedelta(minutes=15)
DAILY_CANCELLATION_RATE = 0.004


class AppointmentStatus(StrEnum):
    SCHEDULED = auto()
    COMPLETED = auto()
    CANCELLED = auto()
    NO_SHOW = auto()


@dataclass(frozen=True, slots=True)
class Appointment:
    appointment_id: str
    patient_id: str
    clinic_id: str
    provider_id: str
    appointment_type: str
    visit_description: str
    booked_at: datetime
    scheduled_at: datetime
    duration_minutes: int
    status: AppointmentStatus
    updated_at: datetime

    @property
    def ends_at(self) -> datetime:
        return self.scheduled_at + timedelta(minutes=self.duration_minutes)

    def attend(self) -> Appointment:
        if random.Random(self.appointment_id).random() < NO_SHOW_RATE:
            return replace(
                self,
                status=AppointmentStatus.NO_SHOW,
                updated_at=self.scheduled_at + NO_SHOW_MARKED_AFTER,
            )
        return replace(self, status=AppointmentStatus.COMPLETED, updated_at=self.ends_at)

    def cancel(self, at: datetime) -> Appointment:
        return replace(self, status=AppointmentStatus.CANCELLED, updated_at=at)

    def reschedule(self, to: datetime, at: datetime) -> Appointment:
        return replace(self, scheduled_at=to, updated_at=at)


@dataclass(frozen=True, slots=True)
class Patient:
    patient_id: str
    first_name: str
    last_name: str
    birth_date: date
    death_date: date | None
    gender: str
    race: str
    ethnicity: str
    city: str
    state: str
    zip_code: str


@dataclass(frozen=True, slots=True)
class Clinic:
    clinic_id: str
    name: str
    address: str
    city: str
    state: str
    zip_code: str
    latitude: float
    longitude: float


@dataclass(frozen=True, slots=True)
class Provider:
    provider_id: str
    clinic_id: str
    name: str
    gender: str
    specialty: str


def appointment_log_path(day: date) -> Path:
    return APPOINTMENTS_DIR / f"{APPOINTMENT_LOG_PREFIX}{day.isoformat()}.csv"


def appointment_log_days() -> list[date]:
    return sorted(
        date.fromisoformat(path.stem.removeprefix(APPOINTMENT_LOG_PREFIX))
        for path in APPOINTMENTS_DIR.glob(f"{APPOINTMENT_LOG_PREFIX}*.csv")
    )


def random_moment(rng: random.Random, start: datetime, end: datetime) -> datetime:
    return start + timedelta(seconds=rng.randrange(int((end - start).total_seconds())))


def read_csv[T](path: Path, record_type: type[T]) -> list[T]:
    record_fields = fields(record_type)
    with path.open(newline="") as file:
        return [
            record_type(**{field.name: _parse(field.type, row[field.name]) for field in record_fields})
            for row in csv.DictReader(file)
        ]


def write_csv[T](path: Path, record_type: type[T], records: Iterable[T]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=[field.name for field in fields(record_type)])
        writer.writeheader()
        writer.writerows(
            {name: _format(value) for name, value in asdict(record).items()} for record in records
        )


def _parse(field_type: type | UnionType, text: str) -> object:
    if isinstance(field_type, UnionType):
        if not text:
            return None
        (field_type,) = (member for member in get_args(field_type) if member is not NoneType)
    if field_type in (date, datetime):
        return field_type.fromisoformat(text)
    return field_type(text)


def _format(value: object) -> object:
    return value.isoformat() if isinstance(value, date) else value
