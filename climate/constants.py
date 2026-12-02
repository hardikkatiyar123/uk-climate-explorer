"""
Reference data for the Met Office UK and regional climate series.

Each file lives at:
    {base}/{parameter_code}/date/{region_slug}.txt
e.g. .../datasets/Tmax/date/UK.txt
"""

# (slug used in the URL, human-readable name)
REGIONS = [
    ("UK", "UK"),
    ("England", "England"),
    ("Wales", "Wales"),
    ("Scotland", "Scotland"),
    ("Northern_Ireland", "Northern Ireland"),
    ("England_and_Wales", "England & Wales"),
    ("England_N", "England N"),
    ("England_S", "England S"),
    ("Scotland_N", "Scotland N"),
    ("Scotland_E", "Scotland E"),
    ("Scotland_W", "Scotland W"),
    ("England_E_and_NE", "England E & NE"),
    ("England_NW_and_N_Wales", "England NW/Wales N"),
    ("Midlands", "Midlands"),
    ("East_Anglia", "East Anglia"),
    ("England_SW_and_S_Wales", "England SW/Wales S"),
    ("England_SE_and_Central_S", "England SE/Central S"),
]

# (code used in the URL, name, unit, description)
PARAMETERS = [
    ("Tmax", "Max temperature", "°C", "Mean of daily maximum air temperature"),
    ("Tmin", "Min temperature", "°C", "Mean of daily minimum air temperature"),
    ("Tmean", "Mean temperature", "°C", "Mean of daily mean air temperature"),
    ("Sunshine", "Sunshine", "hours", "Total hours of bright sunshine"),
    ("Rainfall", "Rainfall", "mm", "Total precipitation"),
    ("Raindays1mm", "Rain days ≥1.0mm", "days", "Number of days with at least 1 mm of rain"),
    ("AirFrost", "Days of air frost", "days", "Number of days with air frost"),
]

MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
SEASONS = ["win", "spr", "sum", "aut"]
ANNUAL = "ann"
PERIODS = MONTHS + SEASONS + [ANNUAL]

PERIOD_LABELS = {
    "jan": "January", "feb": "February", "mar": "March", "apr": "April",
    "may": "May", "jun": "June", "jul": "July", "aug": "August",
    "sep": "September", "oct": "October", "nov": "November", "dec": "December",
    "win": "Winter (Dec–Feb)", "spr": "Spring (Mar–May)",
    "sum": "Summer (Jun–Aug)", "aut": "Autumn (Sep–Nov)",
    "ann": "Annual",
}
