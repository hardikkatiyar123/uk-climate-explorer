"""Download Met Office series files over HTTP with retries."""
import requests
from django.conf import settings
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

USER_AGENT = "UKClimateExplorer/1.0 (+https://github.com/; educational project)"


def build_url(parameter_code: str, region_slug: str, order: str = "date") -> str:
    """e.g. build_url('Tmax', 'UK') -> .../datasets/Tmax/date/UK.txt"""
    base = settings.METOFFICE_BASE_URL.rstrip("/")
    return f"{base}/{parameter_code}/{order}/{region_slug}.txt"


def _session() -> requests.Session:
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=1.0,  # waits 1s, 2s, 4s between attempts
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.mount("http://", HTTPAdapter(max_retries=retry))
    session.headers["User-Agent"] = USER_AGENT
    return session


def fetch_text(url: str) -> str:
    """Return the file's text, raising requests.HTTPError on 4xx/5xx."""
    response = _session().get(url, timeout=settings.METOFFICE_TIMEOUT)
    response.raise_for_status()
    response.encoding = response.encoding or "utf-8"
    return response.text
