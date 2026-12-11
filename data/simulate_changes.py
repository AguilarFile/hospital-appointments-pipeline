import argparse
import random
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from itertools import chain

from scheduling import (
    DAILY_CANCELLATION_RATE,
    PENDING_BOOKINGS_CSV,
    Appointment,
    AppointmentStatus,
    appointment_log_days,
    appointment_log_path,
    random_moment,
    read_csv,
    write_csv,
)

DAILY_RESCHEDULE_RATE = 0.006
MAX_RESCHEDULE_SHIFT_DAYS = 14


@dataclass(frozen=True, slots=True)
class DayChanges:
    bookings: list[Appointment]
    visits: list[Appointment]
    reschedules: list[Appointment]
    cancellations: list[Appointment]

    @property
    def log(self) -> list[Appointment]:
        return sorted(
            chain(self.bookings, self.visits, self.reschedules, self.cancellations),
            key=lambda change: change.updated_at,
        )

    def __str__(self) -> str:
        no_shows = sum(visit.status is AppointmentStatus.NO_SHOW for visit in self.visits)
        return (
            f"{len(self.bookings)} booked, {len(self.reschedules)} rescheduled, "
            f"{len(self.cancellations)} cancelled, {len(self.visits) - no_shows} completed, "
            f"{no_shows} no-shows"
        )


def main() -> None:
    args = parse_args()
    logged_days = appointment_log_days()
    if not logged_days:
        raise SystemExit("No appointment data found. Run generate.py first.")
    today = datetime.now(UTC).date()
    days = [logged_days[-1] + timedelta(days=offset) for offset in range(1, args.count + 1)]
    if days[-1] > today:
        raise SystemExit(
            f"The simulated clock is at {logged_days[-1]}; {args.count} more batch(es) would pass "
            f"today ({today}). Run generate.py again to start over."
        )
    appointments = current_appointments(logged_days)
    pending = read_csv(PENDING_BOOKINGS_CSV, Appointment)
    for day in days:
        changes = simulate_day(day, appointments, pending, random.Random(f"{args.seed}:{day}"))
        write_csv(appointment_log_path(day), Appointment, changes.log)
        appointments |= {change.appointment_id: change for change in changes.log}
        print(f"{day}: {changes}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Write the next day's appointment changes: bookings, reschedules, "
        "cancellations, completed visits and no-shows."
    )
    parser.add_argument("--count", type=int, default=1, help="how many daily batches to write")
    parser.add_argument("--seed", type=int, default=42, help="random seed, for repeatable output")
    return parser.parse_args()


def current_appointments(days: Iterable[date]) -> dict[str, Appointment]:
    return {
        appointment.appointment_id: appointment
        for day in days
        for appointment in read_csv(appointment_log_path(day), Appointment)
    }


def simulate_day(
    day: date,
    appointments: dict[str, Appointment],
    pending: list[Appointment],
    rng: random.Random,
) -> DayChanges:
    start = datetime.combine(day, time(), UTC)
    end = start + timedelta(days=1)
    bookings = [booking for booking in pending if start <= booking.booked_at < end]
    state = appointments | {booking.appointment_id: booking for booking in bookings}
    scheduled = [
        appointment
        for appointment in state.values()
        if appointment.status is AppointmentStatus.SCHEDULED
    ]
    visits = [
        attended
        for appointment in scheduled
        if appointment.scheduled_at < end and (attended := appointment.attend()).updated_at < end
    ]
    future_changes = [
        change
        for appointment in scheduled
        if appointment.scheduled_at >= end
        and (change := change_future(appointment, start, end, rng)) is not None
    ]
    return DayChanges(
        bookings=bookings,
        visits=visits,
        reschedules=[change for change in future_changes if change.status is AppointmentStatus.SCHEDULED],
        cancellations=[change for change in future_changes if change.status is AppointmentStatus.CANCELLED],
    )


def change_future(
    appointment: Appointment, start: datetime, end: datetime, rng: random.Random
) -> Appointment | None:
    earliest = max(start, appointment.updated_at + timedelta(seconds=1))
    roll = rng.random()
    if earliest >= end or roll >= DAILY_CANCELLATION_RATE + DAILY_RESCHEDULE_RATE:
        return None
    at = random_moment(rng, earliest, end)
    if roll < DAILY_CANCELLATION_RATE:
        return appointment.cancel(at)
    shift = timedelta(days=rng.randint(1, MAX_RESCHEDULE_SHIFT_DAYS))
    moved = appointment.scheduled_at - shift
    return appointment.reschedule(moved if moved >= end else appointment.scheduled_at + shift, at)


if __name__ == "__main__":
    main()
