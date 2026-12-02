"""
Glue between the parser and the database.

`load_dataset` downloads (or receives) one file, parses it and upserts the
values. Upserting means re-running the loader updates existing rows instead
of creating duplicates, so it is safe to schedule it to refresh the data.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from django.db import transaction

from climate.models import ClimateRecord, IngestionLog, Parameter, Region
from climate.services.fetcher import build_url, fetch_text
from climate.services.parser import parse_metoffice_text

logger = logging.getLogger(__name__)


@dataclass
class LoadResult:
    region: str
    parameter: str
    ok: bool
    rows: int = 0
    message: str = ""


def save_text(region: Region, parameter: Parameter, text: str, source_url: str) -> LoadResult:
    """Parse `text` and upsert its values. Records the attempt in IngestionLog."""
    try:
        parsed = parse_metoffice_text(text)
        objects = [
            ClimateRecord(
                region=region, parameter=parameter,
                year=r["year"], period=r["period"], value=r["value"],
            )
            for r in parsed.records
        ]
        with transaction.atomic():
            ClimateRecord.objects.bulk_create(
                objects,
                batch_size=1000,
                update_conflicts=True,
                unique_fields=["region", "parameter", "year", "period"],
                update_fields=["value"],
            )
        IngestionLog.objects.create(
            region=region, parameter=parameter, source_url=source_url,
            status=IngestionLog.STATUS_SUCCESS, rows_saved=len(objects),
            source_last_updated=parsed.last_updated[:64],
            message="; ".join(parsed.warnings)[:2000],
        )
        return LoadResult(region.slug, parameter.code, True, len(objects))
    except Exception as exc:  # noqa: BLE001 - we log every failure and continue
        logger.exception("Failed to save %s/%s", region.slug, parameter.code)
        IngestionLog.objects.create(
            region=region, parameter=parameter, source_url=source_url,
            status=IngestionLog.STATUS_FAILED, message=str(exc)[:2000],
        )
        return LoadResult(region.slug, parameter.code, False, message=str(exc))


def load_dataset(region: Region, parameter: Parameter) -> LoadResult:
    """Download one file from the Met Office and store it."""
    url = build_url(parameter.code, region.slug)
    try:
        text = fetch_text(url)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Download failed for %s: %s", url, exc)
        IngestionLog.objects.create(
            region=region, parameter=parameter, source_url=url,
            status=IngestionLog.STATUS_FAILED, message=f"Download failed: {exc}"[:2000],
        )
        return LoadResult(region.slug, parameter.code, False, message=str(exc))
    return save_text(region, parameter, text, url)


def load_many(regions, parameters, workers: int = 6, on_result=None, pairs=None) -> list[LoadResult]:
    """
    Load every region x parameter combination.

    Downloads run in parallel threads (network-bound), while database writes
    happen one at a time in the main thread, which keeps SQLite happy.
    """
    if pairs is None:
        pairs = [(r, p) for r in regions for p in parameters]
    results: list[LoadResult] = []

    def download(pair):
        region, parameter = pair
        url = build_url(parameter.code, region.slug)
        try:
            return pair, url, fetch_text(url), None
        except Exception as exc:  # noqa: BLE001
            return pair, url, None, exc

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(download, pair) for pair in pairs]
        for future in as_completed(futures):
            (region, parameter), url, text, error = future.result()
            if error is not None:
                IngestionLog.objects.create(
                    region=region, parameter=parameter, source_url=url,
                    status=IngestionLog.STATUS_FAILED, message=f"Download failed: {error}"[:2000],
                )
                result = LoadResult(region.slug, parameter.code, False, message=str(error))
            else:
                result = save_text(region, parameter, text, url)
            results.append(result)
            if on_result:
                on_result(result)
    return results


def load_from_directory(directory: Path, regions, parameters, on_result=None, pairs=None) -> list[LoadResult]:
    """
    Offline loading from files named '{Parameter}_{Region}.txt'
    (e.g. 'Tmax_UK.txt'). Useful for tests or when the network is blocked.
    """
    if pairs is None:
        pairs = [(r, p) for r in regions for p in parameters]
    results = []
    for region, parameter in pairs:
        path = Path(directory).resolve() / f"{parameter.code}_{region.slug}.txt"
        if not path.exists():
            continue
        result = save_text(region, parameter, path.read_text(encoding="utf-8"), path.as_uri())
        results.append(result)
        if on_result:
            on_result(result)
    return results
