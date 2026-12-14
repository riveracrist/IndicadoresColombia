import unittest
from datetime import datetime, timezone

from colombia_indicators.models import CSV_FIELDS
from colombia_indicators.reports.weekly import _comparison, render_weekly_report


def row(**values):
    defaults = {field: "" for field in CSV_FIELDS}
    defaults.update(
        {
            "indicator": "TRM",
            "measure": "trm",
            "instrument_code": "USD/COP",
            "instrument_name": "Dólar",
            "publication_date": "2026-12-10",
            "effective_date": "2026-12-10",
            "value": "3530.93",
            "unit": "COP por USD",
            "currency": "COP",
            "issuer": "SFC",
            "source_url": "https://www.superfinanciera.gov.co/",
            "extracted_at": "2026-12-10T00:00:00+00:00",
            "reference_period": "2026-12-10",
            "validation_status": "validado",
        }
    )
    defaults.update(values)
    return defaults


class WeeklyReportTests(unittest.TestCase):
    def test_formats_comparisons_with_spanish_number_separators(self):
        self.assertEqual(
            _comparison({"value": "998766"}, {"value": "1000000"}),
            "-1.234,00 (-0,12 %)",
        )
        self.assertEqual(
            _comparison(
                {"value": "6.62"}, {"value": "6.45"}, percentage_points=True
            ),
            "+0,17 puntos porcentuales",
        )

    def test_includes_latest_data_and_source(self):
        report = render_weekly_report(
            [row()],
            [],
            [],
            datetime(2026, 12, 13, tzinfo=timezone.utc),
        )
        self.assertIn("3.530,93 COP por USD", report)
        self.assertIn("https://www.superfinanciera.gov.co/", report)
        self.assertIn("2026-12-13", report)

    def test_labels_banrep_trm_source_correctly(self):
        report = render_weekly_report(
            [
                row(
                    issuer="Banco de la República",
                    source_url="https://totoro.banrep.gov.co/sdmx/rest/data/DF_TRM",
                )
            ],
            [],
            [],
            datetime(2026, 12, 14, tzinfo=timezone.utc),
        )
        self.assertIn(
            '<a href="https://totoro.banrep.gov.co/sdmx/rest/data/DF_TRM">'
            "Banco de la República</a>",
            report,
        )
