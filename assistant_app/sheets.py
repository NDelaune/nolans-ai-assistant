"""Bounded, read-only workbook inspection and deterministic analysis."""
import csv
import io
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import PurePath, PurePosixPath
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter, range_boundaries

MAX_BYTES = 6 * 1024 * 1024
MAX_ROWS = 10000
MAX_COLS = 64
MAX_TEXT = 4096


def extension(data, filename):
    suffix = PurePath(filename).suffix.lower()
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Choose a nonempty file up to 6 MiB.")
    if suffix not in {".xlsx", ".csv"}:
        raise ValueError("Choose .xlsx or UTF-8 .csv. Macro-enabled and legacy Excel files are not supported.")
    if suffix == ".xlsx":
        try:
            with ZipFile(io.BytesIO(data)) as z:
                entries = z.infolist()
                if len(entries) > 1000 or sum(i.file_size for i in entries) > 32 * 1024 * 1024:
                    raise ValueError("The expanded workbook is too large.")
                names = set()
                expanded = 1024 * 1024
                for item in entries:
                    name = item.filename.casefold()
                    parts = PurePosixPath(name).parts
                    if (not parts or name.startswith("/") or "\\" in name or ":" in name
                            or any(piece in {".", ".."} for piece in name.rstrip("/").split("/"))
                            or name in names):
                        raise ValueError("This workbook contains invalid or repeated archive entries.")
                    names.add(name)
                    if item.flag_bits & 1 or item.compress_type not in {ZIP_STORED, ZIP_DEFLATED}:
                        raise ValueError("Encrypted or unusually compressed workbooks are not supported.")
                    if item.file_size > 8 * expanded:
                        raise ValueError("The workbook contains a worksheet or other part too large to read.")
                    if ("vbaproject" in name or name == "xl/connections.xml"
                            or name.startswith(("xl/externallinks/", "xl/embeddings/", "xl/activex/", "xl/macrosheets/"))):
                        raise ValueError("Workbooks with macros, external data links, or embedded objects are not supported.")
                if not {"[content_types].xml", "xl/workbook.xml"}.issubset(names):
                    raise ValueError("This archive is missing required Excel workbook files.")
        except BadZipFile as exc:
            raise ValueError("This is not a valid .xlsx file.") from exc
    return suffix


def open_xlsx(data, cached):
    try:
        return load_workbook(io.BytesIO(data), read_only=True, data_only=cached, keep_links=False)
    except Exception as exc:
        raise ValueError("This workbook could not be opened safely.") from exc


def inspect(data, filename):
    if extension(data, filename) == ".csv":
        return ["CSV"]
    wb = open_xlsx(data, True)
    try:
        return wb.sheetnames
    finally:
        wb.close()


def selection(region, max_col, max_row):
    if not region:
        if not max_col or not max_row:
            raise ValueError("This worksheet has no dimensions. Choose an explicit range, such as A1:F200.")
        bounds = (1, 1, max_col, max_row)
    else:
        if not re.fullmatch(r"[A-Za-z]{1,3}[1-9]\d{0,6}:[A-Za-z]{1,3}[1-9]\d{0,6}", region):
            raise ValueError("Use a range like A1:F200.")
        bounds = range_boundaries(region.upper())
    a, b, c, d = bounds
    if not (1 <= a <= c <= MAX_COLS and 1 <= b <= d <= MAX_ROWS):
        raise ValueError("Choose an ordered range within the first 64 columns and 10,000 rows.")
    return bounds


def plain(value):
    if value is None or value == "":
        return None
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, str) and len(value) > MAX_TEXT:
        raise ValueError("A selected cell exceeds 4,096 characters. Choose a smaller range without that cell.")
    return value


def read_table(data, filename, sheet="", region="", header=1):
    suffix = extension(data, filename)
    missing_formula = cached_formula = errors = 0
    if suffix == ".csv":
        try:
            all_rows = []
            for row in csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True):
                if len(row) > MAX_COLS or len(all_rows) >= MAX_ROWS:
                    raise ValueError("CSV exceeds 64 columns or 10,000 rows.")
                all_rows.append(row)
        except (UnicodeError, csv.Error) as exc:
            raise ValueError("Use a valid UTF-8 comma-separated CSV file.") from exc
        if not all_rows or not any(all_rows):
            raise ValueError("Empty CSV.")
        width = max(map(len, all_rows))
        a, b, c, d = selection(region, width, len(all_rows))
        rows = [[plain((row + [None] * c)[i]) for i in range(a - 1, c)]
                for row in all_rows[b - 1:d]]
        sheet = "CSV"
    else:
        form = open_xlsx(data, False)
        try:
            cache = open_xlsx(data, True)
            try:
                sheet = sheet or cache.sheetnames[0]
                if sheet not in cache.sheetnames:
                    raise ValueError("Choose an existing worksheet.")
                ws, wf = cache[sheet], form[sheet]
                a, b, c, d = selection(region, ws.max_column, ws.max_row)
                rows = []
                for idx, (vals, raw) in enumerate(zip(
                    ws.iter_rows(min_row=b, max_row=d, min_col=a, max_col=c),
                    wf.iter_rows(min_row=b, max_row=d, min_col=a, max_col=c),
                    strict=True,
                ), b):
                    row = []
                    for vc, fc in zip(vals, raw, strict=True):
                        val = vc.value
                        if idx >= header and fc.data_type == "f":
                            if val is None:
                                missing_formula += 1
                            else:
                                cached_formula += 1
                        if idx >= header and vc.data_type == "e":
                            errors += 1
                            val = None
                        row.append(plain(val))
                    rows.append(row)
            finally:
                cache.close()
        finally:
            form.close()
    if not b <= header < b + len(rows):
        raise ValueError("The header row must be inside the selected data.")
    headers = [str(v).strip() if v is not None else "" for v in rows[header - b]]
    if not all(headers) or len({h.casefold() for h in headers}) != len(headers):
        raise ValueError("The selected header row needs nonblank, unique column names.")
    numbered = [(i, row) for i, row in enumerate(rows[header - b + 1:], header + 1)
                if any(v is not None for v in row)]
    last = min(d, b + len(rows) - 1)
    cite = f"{sheet}!{get_column_letter(a)}{header}:{get_column_letter(c)}{last}"
    return headers, numbered, cite, dict(missing_formula=missing_formula, cached_formula=cached_formula, cell_errors=errors)


def number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        if isinstance(value, (int, float)):
            # Excel stores numeric cells as numbers, not text. Use the shortest
            # round-trip representation of floats, then expand any exponent.
            n = Decimal(str(value))
            if not n.is_finite():
                return None
            s = format(n, "f")
            if "." in s:
                s = s.rstrip("0").rstrip(".")
        elif isinstance(value, str):
            s = value.strip()
        else:
            return None
        if not re.fullmatch(r"[+-]?(?:\d{1,15}(?:\.\d{1,10})?|\.\d{1,10})", s):
            return None
        return Decimal(s)
    except InvalidOperation:
        return None


def display_number(value):
    # Give identical output for numeric Excel cells and CSV strings without rounding away precision.
    whole, _, fraction = format(value, "f").partition(".")
    return whole + "." + fraction.rstrip("0").ljust(2, "0")

def analyze(headers, rows, cite, warnings, amount="", group="", date_column="", start="", end="", duplicate_key="", duplicates="keep"):
    names = {x: i for i, x in enumerate(headers)}
    for col in (amount, group, date_column, duplicate_key):
        if col and col not in names:
            raise ValueError("Select a valid column from Preview.")
    if duplicates not in {"keep", "first", "last"}:
        raise ValueError("Unknown duplicate policy.")
    if (start or end) and not date_column:
        raise ValueError("Select a date column for a date filter.")
    try:
        lo = date.fromisoformat(start) if start else None
        hi = date.fromisoformat(end) if end else None
    except ValueError as exc:
        raise ValueError("Choose dates in YYYY-MM-DD format.") from exc
    if lo and hi and lo > hi:
        raise ValueError("Start date must precede or equal the end date.")
    filtered = []
    excluded_dates = invalid_dates = 0
    for i, row in rows:
        if lo or hi:
            try:
                day = date.fromisoformat(str(row[names[date_column]]).split("T")[0].split(" ")[0])
            except ValueError:
                invalid_dates += 1
                continue
            if (lo and day < lo) or (hi and day > hi):
                excluded_dates += 1
                continue
        filtered.append((i, row))
    counts = Counter()
    dup_rows = []
    winners = {}
    for i, row in filtered:
        # Blank keys never collapse together. Entire-row keys preserve cell types.
        key = (str(row[names[duplicate_key]]).strip(),) if duplicate_key else tuple((type(x).__name__, x) for x in row)
        if duplicate_key and (row[names[duplicate_key]] is None or key == ("",)):
            key = ("__blank__", i)
        counts[key] += 1
        if counts[key] > 1:
            dup_rows.append(i)
        if key not in winners or duplicates == "last":
            winners[key] = (i, row)
    kept = filtered if duplicates == "keep" else sorted(winners.values(), key=lambda x: x[0])
    missing = dict.fromkeys(headers, 0)
    totals = defaultdict(Decimal)
    total = Decimal(0)
    numeric = invalid_amounts = 0
    with localcontext() as ctx:
        ctx.prec = 36
        for _, row in kept:
            for h, value in zip(headers, row, strict=True):
                missing[h] += int(value is None)
            if amount:
                n = number(row[names[amount]])
                if n is None:
                    invalid_amounts += 1
                    continue
                total += n
                numeric += 1
                if group:
                    value = row[names[group]]
                    totals[None if value is None else str(value)] += n
    # Missing is not a user-entered string. Assign an unused display label
    # only after grouping, preserving the report's label/value pair format.
    missing_label = "(missing category)"
    ordinal = 2
    while missing_label in totals:
        missing_label = f"(missing category {ordinal})"
        ordinal += 1
    grouped = sorted(
        ((missing_label if key is None else key, value) for key, value in totals.items()),
        key=lambda entry: (entry[1].copy_negate(), entry[0]),
    )
    return {"reference": cite, "rows": len(kept), "data_rows": len(rows), "amount_column": amount,
            "group_column": group, "total": display_number(total) if amount and numeric else None,
            "group_totals": [[k, display_number(v)] for k, v in grouped[:100]],
            "groups_omitted": max(0, len(grouped) - 100),
            "numeric_rows": numeric, "invalid_amounts": invalid_amounts, "missing_by_column": missing,
            "duplicate_count": len(dup_rows), "duplicate_rows": dup_rows[:100], "duplicate_policy": duplicates,
            "duplicate_key": duplicate_key or "entire row",
            "excluded_by_date": excluded_dates, "invalid_dates": invalid_dates, "start": start,
            "end": end, "date_column": date_column, **warnings}
