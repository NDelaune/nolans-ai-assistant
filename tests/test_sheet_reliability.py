import csv
import io
import tempfile
import unittest
from decimal import Decimal

from openpyxl import Workbook

from assistant_app.server import create_app
from assistant_app.sheets import number
from tests.test_assistant import local_client


class SheetReliabilityTests(unittest.TestCase):
    def make_report(self, client, rows, suffix):
        if suffix == "xlsx":
            out = io.BytesIO()
            workbook = Workbook()
            for row in rows:
                workbook.active.append(row)
            workbook.save(out)
            workbook.close()
            data = out.getvalue()
        else:
            out = io.StringIO(newline="")
            csv.writer(out).writerows(rows)
            data = out.getvalue().encode("utf-8")

        response = client.post(
            "/api/spreadsheet/report",
            params={"filename": f"expenses.{suffix}", "amount": "Amount", "group": "Category"},
            content=data,
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_excel_and_csv_totals_exclusions_and_group_labels_match(self):
        header = ("Category", "Amount")
        shared = [(None, 5), ("(blank)", 7), ("(missing category)", 2),
                  ("(missing category 2)", 3), ("Food", "not a number")]
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(directory, scanner=lambda *_: None)
            with local_client(app) as client:
                excel = self.make_report(client, [header, ("Food", 0.00001), *shared], "xlsx")
                csv_report = self.make_report(client, [header, ("Food", "0.00001"), *shared], "csv")
        for key in ("total", "group_totals", "rows", "data_rows", "numeric_rows",
                    "invalid_amounts", "missing_by_column"):
            self.assertEqual(excel[key], csv_report[key], key)
        self.assertEqual(excel["total"], "17.00001")
        self.assertEqual(excel["numeric_rows"], 5)
        self.assertEqual(excel["invalid_amounts"], 1)
        self.assertEqual(excel["missing_by_column"]["Category"], 1)
        self.assertEqual(dict(excel["group_totals"]), {
            "(blank)": "7.00", "(missing category 3)": "5.00",
            "(missing category 2)": "3.00", "(missing category)": "2.00", "Food": "0.00001",
        })

    def test_native_parsing_preserves_amount_bounds_and_rejects_non_finite_values(self):
        self.assertEqual(number(1e-10), Decimal("0.0000000001"))
        self.assertEqual(number(-1e-5), Decimal("-0.00001"))
        for value in (True, float("nan"), float("inf"), 1e-11, 1e15, "1e-05"):
            with self.subTest(value=value):
                self.assertIsNone(number(value))
