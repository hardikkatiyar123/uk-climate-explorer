"""Statistics over a single climate series, shared by the API and the chat."""
from __future__ import annotations

from statistics import mean

from climate.models import ClimateRecord, Parameter, Region


def get_series(region: Region, parameter: Parameter, period: str,
               year_from: int | None = None, year_to: int | None = None) -> list[dict]:
    """[{year, value}] in year order, including years with no value (value=None)."""
    qs = ClimateRecord.objects.filter(region=region, parameter=parameter, period=period)
    if year_from:
        qs = qs.filter(year__gte=year_from)
    if year_to:
        qs = qs.filter(year__lte=year_to)
    return [{"year": y, "value": v} for y, v in qs.order_by("year").values_list("year", "value")]


def linear_trend_per_decade(points: list[dict]) -> float | None:
    """Least-squares slope of value against year, multiplied by 10."""
    pts = [(p["year"], p["value"]) for p in points if p["value"] is not None]
    if len(pts) < 3:
        return None
    xs, ys = zip(*pts)
    x_mean, y_mean = mean(xs), mean(ys)
    denominator = sum((x - x_mean) ** 2 for x in xs)
    if denominator == 0:
        return None
    slope = sum((x - x_mean) * (y - y_mean) for x, y in pts) / denominator
    return round(slope * 10, 3)


def summarise(points: list[dict]) -> dict:
    """Count, mean, extremes, trend and a recent-vs-baseline comparison."""
    valid = [p for p in points if p["value"] is not None]
    if not valid:
        return {"count": 0}
    highest = max(valid, key=lambda p: p["value"])
    lowest = min(valid, key=lambda p: p["value"])
    values = [p["value"] for p in valid]

    baseline = [p["value"] for p in valid if 1961 <= p["year"] <= 1990]
    recent = valid[-10:]
    summary = {
        "count": len(valid),
        "first_year": valid[0]["year"],
        "last_year": valid[-1]["year"],
        "mean": round(mean(values), 2),
        "highest": highest,
        "lowest": lowest,
        "latest": valid[-1],
        "trend_per_decade": linear_trend_per_decade(valid),
        "recent_10yr_mean": round(mean(p["value"] for p in recent), 2),
        "baseline_1961_1990_mean": round(mean(baseline), 2) if baseline else None,
    }
    if summary["baseline_1961_1990_mean"] is not None:
        summary["recent_vs_baseline"] = round(
            summary["recent_10yr_mean"] - summary["baseline_1961_1990_mean"], 2)
    return summary
