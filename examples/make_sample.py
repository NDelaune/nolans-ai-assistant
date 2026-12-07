"""Generate a small synthetic workbook for the first local demo."""
from datetime import date
from pathlib import Path

from openpyxl import Workbook

target = Path("sample-expenses.xlsx")
book = Workbook()
sheet = book.active
sheet.title = "Expenses"
sheet.append(("ID", "Category", "Amount", "Date"))
for row in (
    (1, "Food", 12.45, date(2026, 12, 2)),
    (2, "Office", 8.30, date(2026, 12, 3)),
    (3, "Food", 5.25, date(2026, 12, 5)),
    (3, "Food", 5.25, date(2026, 12, 5)),
):
    sheet.append(row)
with target.open("xb") as handle:
    book.save(handle)
book.close()
print("Created sample-expenses.xlsx; expected total after keeping the first row per ID: 26.00")
