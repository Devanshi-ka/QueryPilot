"""Build a bounded profile as validated CSV records are imported."""

from dataclasses import dataclass
from datetime import date
from decimal import Context, Decimal
import re
from sys import getsizeof
from typing import Literal


DataType = Literal["Numbers", "Dates", "Text", "Mixed values", "No values"]
NUMBER = re.compile(r"[+-]?(?:(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,12})?|\.[0-9]{1,12})")
ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
MAX_DISTINCT_VALUES = 256
MAX_TRACKED_VALUE_LENGTH = 128
COLUMN_VALUE_BUDGET_BYTES = 16 * 1024
# Allow room for dictionary entries and their counts in addition to string objects.
COUNT_ENTRY_BYTES = 96
MAX_FREQUENT_VALUES = 5


@dataclass(frozen=True, slots=True)
class NumberStatistics:
    minimum: Decimal
    maximum: Decimal
    average: Decimal


@dataclass(frozen=True, slots=True)
class DateStatistics:
    earliest: date
    latest: date


@dataclass(frozen=True, slots=True)
class FrequentValue:
    value: str
    count: int


@dataclass(frozen=True, slots=True)
class ColumnProfile:
    label: str
    data_type: DataType
    record_count: int
    empty_count: int
    non_empty_count: int
    distinct_count: int | None
    numbers: NumberStatistics | None
    dates: DateStatistics | None
    frequent_values: tuple[FrequentValue, ...] | None

    def retained_bytes(self) -> int:
        """Estimate stored profile memory. The registry already counts the shared label."""
        return 1024 + sum(128 + getsizeof(item.value) for item in self.frequent_values or ())


class ColumnProfiler:
    def __init__(self, label: str):
        self.label = label
        self.filled = 0
        self.kind: DataType = "No values"
        # 18 whole digits, 12 fractional digits and up to 50,000 records fit in this precision.
        self.decimal = Context(prec=40)
        self.total = Decimal(0)
        self.minimum: Decimal | None = None
        self.maximum: Decimal | None = None
        self.earliest: date | None = None
        self.latest: date | None = None
        self.counts: dict[str, int] | None = {}
        self.count_bytes = 0

    def add(self, original: str) -> None:
        value = original.strip()
        if not value:
            return
        self.filled += 1
        self._count_value(original)
        if self.kind == "Mixed values":
            return

        detected: DataType = "Text"
        number = None
        day = None
        if len(value) <= 32 and NUMBER.fullmatch(value):
            number = Decimal(value)
            detected = "Numbers"
        elif len(value) == 10 and ISO_DATE.fullmatch(value):
            try:
                day = date.fromisoformat(value)
            except ValueError:
                pass
            else:
                detected = "Dates"

        if self.kind not in ("No values", detected):
            self.kind = "Mixed values"
            return
        self.kind = detected
        if number is not None:
            self.total = self.decimal.add(self.total, number)
            self.minimum = number if self.minimum is None else min(self.minimum, number)
            self.maximum = number if self.maximum is None else max(self.maximum, number)
        if day is not None:
            self.earliest = day if self.earliest is None else min(self.earliest, day)
            self.latest = day if self.latest is None else max(self.latest, day)

    def _count_value(self, value: str) -> None:
        counts = self.counts
        if counts is None:
            return
        if len(value) > MAX_TRACKED_VALUE_LENGTH:
            self.counts = None
            return
        if value in counts:
            counts[value] += 1
            return
        cost = getsizeof(value) + COUNT_ENTRY_BYTES
        if len(counts) >= MAX_DISTINCT_VALUES or self.count_bytes + cost > COLUMN_VALUE_BUDGET_BYTES:
            self.counts = None
            return
        counts[value] = 1
        self.count_bytes += cost

    def finish(self, records: int) -> ColumnProfile:
        numbers = None
        dates = None
        frequent = None
        if self.kind == "Numbers":
            assert self.minimum is not None and self.maximum is not None
            numbers = NumberStatistics(self.minimum, self.maximum, self.decimal.divide(self.total, self.filled))
        if self.kind == "Dates":
            assert self.earliest is not None and self.latest is not None
            dates = DateStatistics(self.earliest, self.latest)
        if self.kind == "Text" and self.counts is not None:
            ranked = sorted(self.counts.items(), key=lambda item: (-item[1], item[0]))
            frequent = tuple(FrequentValue(value, count) for value, count in ranked[:MAX_FREQUENT_VALUES])
        return ColumnProfile(
            self.label, self.kind, records, records - self.filled, self.filled,
            len(self.counts) if self.counts is not None else None, numbers, dates, frequent,
        )
