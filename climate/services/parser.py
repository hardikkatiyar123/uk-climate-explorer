"""
Parser for Met Office "UK and regional series" text files.

File layout (example: Tmax/date/UK.txt):

    Areal values from HadUK-Grid 1km gridded climate data from land surface network
    Source: Met Office National Climate Information Centre
    Monthly, seasonal and annual mean of daily maximum air temperature for UK
    Areal series, starting in 1884
    Last updated 01-Dec-2026 12:20
    year    jan    feb  ...    dec     win     spr     sum     aut     ann
    1884    7.3    6.8  ...    5.8     ---   11.02   18.73   12.10   12.14
    ...
    2026    6.0    7.9  ...    8.5            7.43   13.87   21.31   13.72

Two details matter:
  * Missing values appear either as '---' or as blank space (the current,
    incomplete year has blank cells). Splitting a partial row on whitespace
    would shift values into the wrong columns, so when a row has fewer
    values than the header we read each cell by its column position instead.
    Values are right-aligned under their header names, so each column spans
    from the end of the previous header word to the end of its own.
  * The number of description lines can change, so the header row is found
    by looking for the line that starts with 'year' instead of skipping a
    fixed number of lines.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from climate.constants import PERIODS

MISSING_MARKERS = {"", "---", "--", "-", "n/a", "na"}
_LAST_UPDATED_RE = re.compile(r"last updated\s*(.+)", re.IGNORECASE)


class ParseError(ValueError):
    """Raised when a file does not look like a Met Office series file."""


@dataclass
class ParsedSeries:
    description: list[str] = field(default_factory=list)
    last_updated: str = ""
    columns: list[str] = field(default_factory=list)
    # One dict per value: {"year": 1884, "period": "jan", "value": 7.3 or None}
    records: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def years(self) -> list[int]:
        return sorted({r["year"] for r in self.records})


def parse_value(cell: str) -> float | None:
    """Convert one cell to a float, or None if it is a missing-value marker."""
    cell = cell.strip()
    if cell.lower() in MISSING_MARKERS:
        return None
    return float(cell)


def _split_fixed_width(line: str, header_spans: list[tuple[int, int]]) -> list[str]:
    """Cut a row into cells using the header's column positions."""
    cells = []
    previous_end = 0
    for _start, end in header_spans:
        cells.append(line[previous_end:end].strip())
        previous_end = end
    return cells


def parse_metoffice_text(text: str) -> ParsedSeries:
    """Parse the full text of a Met Office series file into tidy records."""
    if not text or not text.strip():
        raise ParseError("File is empty")

    lines = text.expandtabs(8).splitlines()
    header_index = next(
        (i for i, line in enumerate(lines) if line.strip().lower().startswith("year")), None
    )
    if header_index is None:
        raise ParseError("Could not find the header row starting with 'year'")

    result = ParsedSeries()
    result.description = [line.strip() for line in lines[:header_index] if line.strip()]
    for line in result.description:
        match = _LAST_UPDATED_RE.search(line)
        if match:
            result.last_updated = match.group(1).strip()

    header_line = lines[header_index]
    header_matches = list(re.finditer(r"\S+", header_line))
    columns = [m.group(0).lower() for m in header_matches]
    header_spans = [m.span() for m in header_matches]
    result.columns = columns

    unknown = [c for c in columns[1:] if c not in PERIODS]
    if unknown:
        result.warnings.append(f"Ignoring unknown columns: {', '.join(unknown)}")

    for line_number, line in enumerate(lines[header_index + 1 :], start=header_index + 2):
        if not line.strip():
            continue
        tokens = line.split()
        if not re.fullmatch(r"\d{4}", tokens[0]):
            # Footnotes or other non-data lines.
            result.warnings.append(f"Line {line_number}: skipped non-data line")
            continue

        if len(tokens) == len(columns):
            cells = tokens
        else:
            cells = _split_fixed_width(line, header_spans)

        year = int(cells[0])
        for column, cell in zip(columns[1:], cells[1:]):
            if column not in PERIODS:
                continue
            try:
                value = parse_value(cell)
            except ValueError:
                result.warnings.append(f"Line {line_number}: bad value {cell!r} for {column}")
                value = None
            result.records.append({"year": year, "period": column, "value": value})

    if not result.records:
        raise ParseError("No data rows found")
    return result
