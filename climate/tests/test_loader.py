from unittest import mock

import pytest

from climate.models import ClimateRecord, IngestionLog, Parameter, Region
from climate.services.fetcher import build_url
from climate.services.loader import load_dataset, save_text


def test_save_is_idempotent(loaded, sample_text):
    uk, tmax = loaded
    assert ClimateRecord.objects.count() == 68
    save_text(uk, tmax, sample_text, "https://example.test")
    assert ClimateRecord.objects.count() == 68  # no duplicates


def test_save_updates_changed_values(loaded, sample_text):
    uk, tmax = loaded
    save_text(uk, tmax, sample_text.replace("   7.3", "   9.9", 1), "https://example.test")
    assert ClimateRecord.objects.get(region=uk, parameter=tmax, year=1884, period="jan").value == 9.9


def test_success_is_logged(loaded):
    log = IngestionLog.objects.get()
    assert log.status == IngestionLog.STATUS_SUCCESS
    assert log.rows_saved == 68
    assert log.source_last_updated == "01-Dec-2026 12:20"


@pytest.mark.django_db
def test_bad_file_is_logged_not_raised():
    uk, tmax = Region.objects.get(slug="UK"), Parameter.objects.get(code="Tmax")
    result = save_text(uk, tmax, "<html>not found</html>", "https://example.test")
    assert not result.ok
    assert IngestionLog.objects.get().status == IngestionLog.STATUS_FAILED


@pytest.mark.django_db
def test_download_uses_metoffice_url(sample_text):
    uk, tmax = Region.objects.get(slug="UK"), Parameter.objects.get(code="Tmax")
    with mock.patch("climate.services.loader.fetch_text", return_value=sample_text) as fetch:
        result = load_dataset(uk, tmax)
    fetch.assert_called_once_with(build_url("Tmax", "UK"))
    assert build_url("Tmax", "UK").endswith("/datasets/Tmax/date/UK.txt")
    assert result.ok and result.rows == 68


@pytest.mark.django_db
def test_download_failure_is_logged():
    uk, tmax = Region.objects.get(slug="UK"), Parameter.objects.get(code="Tmax")
    with mock.patch("climate.services.loader.fetch_text", side_effect=OSError("network down")):
        result = load_dataset(uk, tmax)
    assert not result.ok
    assert "network down" in IngestionLog.objects.get().message


@pytest.mark.django_db
def test_only_missing_loads_just_the_gaps(tmp_path, sample_text):
    from django.core.management import call_command

    for region in ("UK", "Wales"):
        (tmp_path / f"Tmax_{region}.txt").write_text(sample_text, encoding="utf-8")
    call_command("load_metoffice", "--region", "UK", "--parameter", "Tmax", "--from-dir", str(tmp_path))
    assert IngestionLog.objects.count() == 1

    call_command("load_metoffice", "--region", "UK", "Wales", "--parameter", "Tmax",
                 "--only-missing", "--from-dir", str(tmp_path))
    assert IngestionLog.objects.count() == 2  # only Wales was loaded the second time
    assert ClimateRecord.objects.filter(region__slug="Wales").count() == 68
