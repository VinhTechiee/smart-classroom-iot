"""Common measurement statistics and scenario result records."""

import math
from dataclasses import dataclass, field
from statistics import fmean, median, stdev


@dataclass
class Result:
    name: str
    scope: str
    description: str
    status: str = "PASS"
    notes: list[str] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)
    metrics: dict[str, dict] = field(default_factory=dict)
    details: dict = field(default_factory=dict)
    # Repeated observations for charts. The rows are the underlying evidence.
    series: dict[str, list[float]] = field(default_factory=dict)
    # What produced the evidence (simulated, hardware, offline, operator). Shown in every report table.
    evidence: str = "NOT MEASURED"
    # The PASS condition this scenario was judged against.
    criterion: str = ""

    def distribution(self, name, values, unit, attempted=None):
        sorted_values = sorted(values)
        count = len(sorted_values)
        if count and any(value < 0 or not math.isfinite(value) for value in sorted_values):
            raise ValueError(f"Invalid observation for {name}")
        if attempted is None:
            attempted = len(self.rows)
        p95 = None
        if count:
            rank = 0.95 * (count - 1)
            below, above = math.floor(rank), math.ceil(rank)
            p95 = sorted_values[below] + (rank - below) * (sorted_values[above] - sorted_values[below])
        self.metrics[name] = {
            "unit": unit, "trials": attempted, "valid": count, "excluded": attempted - count,
            "mean": fmean(sorted_values) if count else None,
            "min": sorted_values[0] if count else None,
            "max": sorted_values[-1] if count else None,
            "median": median(sorted_values) if count else None,
            "stddev": stdev(sorted_values) if count > 1 else None,
            "p95": p95,
        }
        if count:
            self.series[name] = list(values)

    def row_distribution(self, name, unit, attempted=None):
        self.distribution(name, [row[name] for row in self.rows if row.get(name) is not None], unit, attempted)

    def percentage(self, name, numerator, denominator):
        self.metrics[name] = {
            "unit": "%", "numerator": numerator, "denominator": denominator,
            "percentage": 100 * numerator / denominator if denominator else None,
        }

    def fail(self, reason):
        self.status = "FAIL"
        self.notes.append(reason)

    def require_trials(self, name, minimum):
        if self.metrics[name]["valid"] < minimum:
            self.fail(f"{name} has fewer than {minimum} valid trials.")


def elapsed(start, end, divisor=1, *, minimum=0):
    """Return a duration only for integer timestamps with valid ordering."""
    if type(start) is not int or type(end) is not int or start <= 0 or end - start < minimum:
        return None
    return (end - start) / divisor
