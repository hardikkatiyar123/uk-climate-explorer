"""
Question answering over the climate database.

Pipeline (the same in both modes):

  1. Understand  - turn the question into a small, validated "intent":
                   {regions, parameter, period, year_from, year_to, task}
                   * LLM mode:   the LLM returns JSON, which is checked against
                                 the known regions/parameters/periods, so it
                                 cannot invent anything.
                   * Basic mode: keyword matching, no API key needed.
  2. Query       - our own Django ORM code fetches the numbers. The LLM never
                   writes SQL, so there is no injection risk and no made-up data.
  3. Answer      - the LLM writes a short reply using ONLY those numbers,
                   or a template sentence is used in basic mode.

If the LLM call fails for any reason, we fall back to basic mode, so the
chat keeps working.
"""
from __future__ import annotations

import json
import logging
import re

import requests
from django.conf import settings
from django.db.models import Max

from climate.constants import MONTHS, PERIOD_LABELS, PERIODS
from climate.models import ClimateRecord, Parameter, Region
from climate.services.analytics import get_series, summarise

logger = logging.getLogger(__name__)

TASKS = ["value", "highest", "lowest", "average", "trend", "summary"]
DEFAULT_REGION = "UK"
DEFAULT_PARAMETER = "Tmean"
DEFAULT_PERIOD = "ann"

HELP_TEXT = (
    "I answer questions about the Met Office UK climate records stored here: "
    "temperature (max, min, mean), rainfall, sunshine, rain days and air frost, "
    "for the UK and 16 regions, by month, season or year. Try: "
    "\"What was the hottest year in Scotland?\", "
    "\"How much rain fell in Wales in 2020?\" or "
    "\"How has UK summer temperature changed since 1960?\""
)

# --------------------------------------------------------------- vocabulary
REGION_ALIASES = {
    "UK": ["uk", "u.k.", "united kingdom", "britain", "great britain"],
    "England": ["england"],
    "Wales": ["wales"],
    "Scotland": ["scotland"],
    "Northern_Ireland": ["northern ireland", "n. ireland", "n ireland"],
    "England_and_Wales": ["england and wales", "england & wales"],
    "England_N": ["north england", "northern england", "england n", "north of england"],
    "England_S": ["south england", "southern england", "england s", "south of england"],
    "Scotland_N": ["north scotland", "northern scotland", "scotland n", "highlands"],
    "Scotland_E": ["east scotland", "eastern scotland", "scotland e"],
    "Scotland_W": ["west scotland", "western scotland", "scotland w"],
    "England_E_and_NE": ["east and north east england", "england e & ne", "north east england",
                         "northeast england", "east england", "eastern england"],
    "England_NW_and_N_Wales": ["north west england", "northwest england", "north wales",
                               "england nw", "nw england"],
    "Midlands": ["midlands", "the midlands"],
    "East_Anglia": ["east anglia"],
    "England_SW_and_S_Wales": ["south west england", "southwest england", "south wales",
                               "sw england", "england sw"],
    "England_SE_and_Central_S": ["south east england", "southeast england", "se england",
                                 "england se", "london", "central southern england"],
}

PARAMETER_KEYWORDS = [  # checked in order; the first match wins
    ("Raindays1mm", ["rain days", "raindays", "rainy days", "days of rain", "wet days", "days with rain"]),
    ("AirFrost", ["air frost", "frost", "frosty", "frostiest"]),
    ("Sunshine", ["sunshine", "sunny", "sunniest", "sunlight", "sun", "dullest"]),
    ("Rainfall", ["rainfall", "rain", "wettest", "driest", "precipitation", "wet", "dry", "rainiest"]),
    ("Tmax", ["max temperature", "maximum temperature", "max temp", "max temps", "maximum temp",
              "tmax", "daytime temperature", "daytime temp", "daily max", "highest temperature"]),
    ("Tmin", ["min temperature", "minimum temperature", "min temp", "min temps", "minimum temp",
              "tmin", "night", "nights", "overnight", "night-time", "lowest temperature"]),
    ("Tmean", ["mean temperature", "average temperature", "mean temp", "average temp", "tmean",
               "temperature", "temperatures", "temp", "warm", "warmer", "warmest",
               "hot", "hottest", "cold", "coldest", "cool", "coolest", "warming", "heat"]),
]

PERIOD_KEYWORDS = {
    "win": ["winter", "winters"], "spr": ["spring", "springs"], "sum": ["summer", "summers"],
    "aut": ["autumn", "autumns", "fall"], "ann": ["annual", "annually", "yearly", "whole year"],
    "jan": ["january", "jan"], "feb": ["february", "feb"], "mar": ["march", "mar"],
    "apr": ["april", "apr"], "may": ["may"], "jun": ["june", "jun"], "jul": ["july", "jul"],
    "aug": ["august", "aug"], "sep": ["september", "sept", "sep"], "oct": ["october", "oct"],
    "nov": ["november", "nov"], "dec": ["december", "dec"],
}

HIGHEST_WORDS = ["hottest", "warmest", "wettest", "sunniest", "highest", "most", "record", "peak",
                 "frostiest", "largest", "biggest", "rainiest", "greatest"]
LOWEST_WORDS = ["coldest", "coolest", "driest", "lowest", "least", "fewest", "dullest", "smallest"]
TREND_WORDS = ["trend", "changed", "change", "changing", "increase", "increased", "increasing",
               "decrease", "decreased", "rising", "risen", "over time", "warming",
               "getting warmer", "getting wetter", "getting colder"]
AVERAGE_WORDS = ["average", "mean", "typical", "normally", "usually"]


def _contains(text: str, phrase: str) -> int:
    """Position of `phrase` as whole words in `text`, or -1."""
    match = re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text)
    return match.start() if match else -1


def _first_word_position(text: str, words: list[str]) -> int:
    positions = [p for p in (_contains(text, w) for w in words) if p >= 0]
    return min(positions) if positions else -1


# ------------------------------------------------------ 1a. basic extraction
def extract_intent_basic(question: str) -> dict:
    text = " " + question.lower().replace("’", "'") + " "
    intent: dict = {"regions": [], "parameter": None, "period": None,
                    "year_from": None, "year_to": None, "task": None, "last_n_years": None}

    # Regions: longest aliases first, blanking each match so that
    # "north scotland" doesn't also count as "scotland".
    working = text
    found = []
    aliases = sorted(((a, slug) for slug, names in REGION_ALIASES.items() for a in names),
                     key=lambda pair: -len(pair[0]))
    for alias, slug in aliases:
        position = _contains(working, alias)
        if position >= 0:
            found.append((position, slug))
            working = working[:position] + " " * len(alias) + working[position + len(alias):]
    intent["regions"] = list(dict.fromkeys(slug for _, slug in sorted(found)))

    for code, words in PARAMETER_KEYWORDS:
        if _first_word_position(text, words) >= 0:
            intent["parameter"] = code
            break

    period_hits = [(p, code) for code, words in PERIOD_KEYWORDS.items()
                   if (p := _first_word_position(text, words)) >= 0]
    if period_hits:
        intent["period"] = min(period_hits)[1]

    # Years: decades ("1990s"), ranges, "since", "before", "last N years".
    decade = re.search(r"\b(1[89]\d0|20\d0)'?s\b", text)
    years = [int(y) for y in re.findall(r"\b(18[89]\d|19\d\d|20\d\d)\b", text)]
    last_n = re.search(r"\b(?:last|past)\s+(\d{1,3})\s+years?\b", text)
    if decade:
        start = int(decade.group(1))
        intent["year_from"], intent["year_to"] = start, start + 9
    elif len(years) >= 2:
        intent["year_from"], intent["year_to"] = min(years), max(years)
    elif len(years) == 1:
        year = years[0]
        if re.search(rf"\b(since|after|from)\s+{year}\b", text):
            intent["year_from"] = year
        elif re.search(rf"\b(before|until|till|up to)\s+{year}\b", text):
            intent["year_to"] = year
        else:
            intent["year_from"] = intent["year_to"] = year
    elif last_n:
        intent["last_n_years"] = int(last_n.group(1))
    elif re.search(r"\b(last|past)\s+decade\b", text):
        intent["last_n_years"] = 10

    # Task: whichever kind of word appears first.
    task_text = text.replace("most recent", "").replace("at most", "")
    single_year = intent["year_from"] is not None and intent["year_from"] == intent["year_to"]
    candidates = []
    for task, words in (("highest", HIGHEST_WORDS), ("lowest", LOWEST_WORDS),
                        ("trend", TREND_WORDS), ("average", AVERAGE_WORDS)):
        position = _first_word_position(task_text, words)
        if position >= 0:
            candidates.append((position, task))
    if single_year:
        intent["task"] = "value"
    elif candidates:
        intent["task"] = min(candidates)[1]
    else:
        intent["task"] = "summary"

    # "average temperature" names the parameter, not the task.
    if intent["task"] == "average" and re.search(r"\b(average|mean) temp", text) and not (
        intent["year_from"] or intent["year_to"] or intent["last_n_years"]
    ):
        intent["task"] = "summary"

    intent["off_topic"] = not (intent["regions"] or intent["parameter"] or intent["period"]
                               or intent["year_from"] or intent["year_to"])
    return intent


# ------------------------------------------------------------ LLM plumbing
def llm_enabled() -> bool:
    provider = settings.LLM_PROVIDER
    if provider == "anthropic":
        return bool(settings.LLM_API_KEY)
    if provider == "openai":
        return bool(settings.LLM_MODEL) and (bool(settings.LLM_API_KEY) or "localhost" in settings.LLM_BASE_URL)
    return False


def call_llm(system: str, user: str, max_tokens: int = 500) -> str:
    """Send one prompt to the configured provider and return the reply text."""
    provider = settings.LLM_PROVIDER
    timeout = settings.LLM_TIMEOUT
    if provider == "anthropic":
        response = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": settings.LLM_API_KEY,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": settings.LLM_MODEL or "claude-haiku-5-5",
                "max_tokens": max_tokens,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            },
            timeout=timeout,
        )
        response.raise_for_status()
        blocks = response.json().get("content", [])
        return "".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()

    # Any OpenAI-compatible endpoint: OpenAI, Groq, Google Gemini, Ollama...
    headers = {"Content-Type": "application/json"}
    if settings.LLM_API_KEY:
        headers["Authorization"] = f"Bearer {settings.LLM_API_KEY}"
    response = requests.post(
        settings.LLM_BASE_URL.rstrip("/") + "/chat/completions",
        headers=headers,
        json={
            "model": settings.LLM_MODEL,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        },
        timeout=timeout,
    )
    response.raise_for_status()
    return (response.json()["choices"][0]["message"]["content"] or "").strip()


def _parse_json_object(text: str) -> dict:
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        raise ValueError("LLM reply contained no JSON object")
    return json.loads(match.group(0))


# -------------------------------------------------------- 1b. LLM extraction
def extract_intent_llm(question: str) -> dict:
    regions = ", ".join(f"{slug} ({', '.join(REGION_ALIASES[slug][:2])})" for slug in REGION_ALIASES)
    parameters = ", ".join(f"{p.code} = {p.name} ({p.unit})" for p in Parameter.objects.all())
    system = (
        "You turn questions about UK climate statistics into JSON for a database query. "
        "Reply with ONLY a JSON object, no prose, with these keys:\n"
        f'  "regions": list of region codes from [{regions}]; empty list if none mentioned\n'
        f'  "parameter": one code from [{parameters}], or null\n'
        f'  "period": one of {PERIODS} (months, win/spr/sum/aut seasons, ann = whole year), or null\n'
        '  "year_from": integer or null, "year_to": integer or null (same value for a single year)\n'
        '  "last_n_years": integer or null (for phrases like "last 20 years")\n'
        f'  "task": one of {TASKS}. value = a value for one specific year; highest/lowest = record '
        "year; average = mean over a range; trend = change over time; summary = general overview\n"
        '  "off_topic": true if the question is not about UK weather/climate data\n'
        'Hints: "hottest/warmest" usually means Tmean unless max/daytime is said; '
        '"wettest/driest" means Rainfall; "sunniest" means Sunshine.'
    )
    return _parse_json_object(call_llm(system, question, max_tokens=300))


def normalise_intent(raw: dict) -> dict:
    """Validate an intent (from either extractor) and fill in defaults."""
    valid_regions = set(Region.objects.values_list("slug", flat=True))
    valid_parameters = set(Parameter.objects.values_list("code", flat=True))

    regions = [r for r in (raw.get("regions") or []) if r in valid_regions][:4]
    parameter = raw.get("parameter") if raw.get("parameter") in valid_parameters else None
    period = raw.get("period") if raw.get("period") in PERIODS else None
    task = raw.get("task") if raw.get("task") in TASKS else "summary"

    def as_year(value):
        try:
            year = int(value)
        except (TypeError, ValueError):
            return None
        return year if 1800 <= year <= 2100 else None

    year_from, year_to = as_year(raw.get("year_from")), as_year(raw.get("year_to"))
    if year_from and year_to and year_from > year_to:
        year_from, year_to = year_to, year_from

    last_n = raw.get("last_n_years")
    if isinstance(last_n, int) and last_n > 0 and not (year_from or year_to):
        latest = ClimateRecord.objects.aggregate(m=Max("year"))["m"]
        if latest:
            year_from, year_to = latest - last_n + 1, latest

    if task == "value" and not (year_from and year_from == year_to):
        task = "summary"

    return {
        "regions": regions or [DEFAULT_REGION],
        "parameter": parameter or DEFAULT_PARAMETER,
        "period": period or DEFAULT_PERIOD,
        "year_from": year_from,
        "year_to": year_to,
        "task": task,
        "off_topic": bool(raw.get("off_topic")),
    }


# ---------------------------------------------------------------- 2. query
def gather_facts(intent: dict) -> dict:
    parameter = Parameter.objects.get(code=intent["parameter"])
    facts = {
        "parameter": {"code": parameter.code, "name": parameter.name, "unit": parameter.unit},
        "period": {"code": intent["period"], "label": PERIOD_LABELS[intent["period"]]},
        "requested_years": [intent["year_from"], intent["year_to"]],
        "regions": [],
        "source": "Met Office HadUK-Grid regional series",
    }
    for region in Region.objects.filter(slug__in=intent["regions"]):
        points = get_series(region, parameter, intent["period"], intent["year_from"], intent["year_to"])
        entry = {"slug": region.slug, "name": region.name, "summary": summarise(points)}
        if len(points) <= 15:
            entry["values"] = points
        facts["regions"].append(entry)
    facts["regions"].sort(key=lambda e: intent["regions"].index(e["slug"]))
    return facts


# --------------------------------------------------------------- 3. answer
def _fmt(value, unit, decimals=1):
    if value is None:
        return "no value"
    number = f"{value:.{decimals}f}" if abs(value) < 1000 else f"{value:,.0f}"
    return f"{number}{unit}" if unit == "°C" else f"{number} {unit}"


def _place(name: str) -> str:
    """'UK' -> 'the UK', so sentences read naturally."""
    return f"the {name}" if name in ("UK", "Midlands") else name


def _comparison(facts: dict, unit: str) -> str:
    """One sentence comparing the averages of the first two regions."""
    entries = [e for e in facts["regions"] if e["summary"].get("count")]
    if len(entries) < 2:
        return ""
    a, b = entries[0], entries[1]
    difference = a["summary"]["mean"] - b["summary"]["mean"]
    if abs(difference) < 0.05:
        return f"On average, {_place(a['name'])} and {_place(b['name'])} are about the same."
    higher, lower = (a, b) if difference > 0 else (b, a)
    return (f"On average, {_place(higher['name'])} is higher than {_place(lower['name'])} "
            f"by {_fmt(abs(difference), unit)}.")


def answer_basic(intent: dict, facts: dict) -> str:
    unit = facts["parameter"]["unit"]
    period_word = facts["period"]["label"].split(" (")[0]
    if facts["period"]["code"] not in MONTHS:  # keep month names capitalised
        period_word = period_word.lower()
    what = f"{period_word} {facts['parameter']['name'].lower()}"
    if facts["period"]["code"] == "ann":
        what = f"annual {facts['parameter']['name'].lower()}"
    sentences = []
    for entry in facts["regions"]:
        s, name = entry["summary"], _place(entry["name"])
        if not s.get("count"):
            year_text = f" for {intent['year_from']}" if intent["year_from"] else ""
            sentences.append(f"There is no recorded {what} for {name}{year_text} yet.")
            continue
        span = f"{s['first_year']}–{s['last_year']}"
        task = intent["task"]
        if task == "value":
            sentences.append(f"In {s['latest']['year']}, the {what} for {name} was "
                             f"{_fmt(s['latest']['value'], unit)}.")
        elif task == "highest":
            sentences.append(f"The highest {what} in {name} ({span}) was "
                             f"{_fmt(s['highest']['value'], unit)} in {s['highest']['year']}.")
        elif task == "lowest":
            sentences.append(f"The lowest {what} in {name} ({span}) was "
                             f"{_fmt(s['lowest']['value'], unit)} in {s['lowest']['year']}.")
        elif task == "trend":
            trend = s["trend_per_decade"]
            direction = "risen" if trend and trend > 0 else "fallen" if trend and trend < 0 else "stayed flat"
            text = (f"In {name}, the {what} has {direction} by about {_fmt(abs(trend or 0), unit, 2)} "
                    f"per decade over {span}.")
            if s.get("baseline_1961_1990_mean") is not None:
                text += (f" The latest 10 years averaged {_fmt(s['recent_10yr_mean'], unit)}, compared with "
                         f"{_fmt(s['baseline_1961_1990_mean'], unit)} in 1961–1990.")
            sentences.append(text)
        elif task == "average":
            sentences.append(f"The average {what} in {name} over {span} was {_fmt(s['mean'], unit)}.")
        else:
            sentences.append(
                f"For {name} ({span}), the {what} averaged {_fmt(s['mean'], unit)}. "
                f"The highest was {_fmt(s['highest']['value'], unit)} in {s['highest']['year']} and the "
                f"lowest {_fmt(s['lowest']['value'], unit)} in {s['lowest']['year']}. "
                f"The most recent value is {_fmt(s['latest']['value'], unit)} ({s['latest']['year']})."
            )
    if len(facts["regions"]) > 1 and intent["task"] in ("summary", "average", "value"):
        sentences.append(_comparison(facts, unit))
    return " ".join(x for x in sentences if x) or HELP_TEXT


def answer_llm(question: str, facts: dict) -> str:
    system = (
        "You answer questions about UK climate using ONLY the JSON facts provided, which come "
        "from the Met Office regional climate series stored in our database. Rules: use only "
        "numbers present in the facts and include units; never invent values; if the facts do "
        "not answer the question, say what you can answer instead; mention the years covered; "
        "keep it to 2-4 plain sentences without markdown."
    )
    user = f"Question: {question}\n\nFacts (JSON):\n{json.dumps(facts, default=str)}"
    return call_llm(system, user, max_tokens=400)


# -------------------------------------------------------------- entry point
def answer_question(question: str) -> dict:
    question = (question or "").strip()
    if not ClimateRecord.objects.exists():
        return {"answer": "The climate data is still loading. Please try again in a minute.",
                "mode": "basic", "intent": {}, "data": {}}

    use_llm = llm_enabled()
    mode = "basic"
    raw_intent = None
    if use_llm:
        try:
            raw_intent = extract_intent_llm(question)
            mode = "llm"
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM intent extraction failed, using basic mode: %s", exc)
    if raw_intent is None:
        raw_intent = extract_intent_basic(question)

    intent = normalise_intent(raw_intent)
    if intent["off_topic"]:
        return {"answer": HELP_TEXT, "mode": mode, "intent": intent, "data": {}}

    facts = gather_facts(intent)
    answer = None
    if mode == "llm":
        try:
            answer = answer_llm(question, facts)
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM answer failed, using basic mode: %s", exc)
            mode = "basic"
    if not answer:
        answer = answer_basic(intent, facts)
    return {"answer": answer, "mode": mode, "intent": intent, "data": facts}
