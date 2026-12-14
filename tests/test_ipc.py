import unittest
from datetime import date
from decimal import Decimal

from colombia_indicators.sources.ipc import parse_bulletin


class IpcParserTests(unittest.TestCase):
    def test_extracts_monthly_and_annual_total_national(self):
        text = """
        DANE Bogotá, 7 de diciembre de 2026
        En el mes de noviembre de 2026, el IPC registró una variación
        de 0,37% en comparación con octubre de 2026.
        En el mes de noviembre de 2026, el IPC registró una variación
        de 6,62% en comparación con noviembre de 2025.
        """
        rows = parse_bulletin(
            text, "https://www.dane.gov.co/files/operaciones/IPC/nov2026/bol-IPC-nov2026.pdf"
        )
        self.assertEqual(len(rows), 2)
        by_measure = {row.measure: row for row in rows}
        self.assertEqual(by_measure["variacion_mensual"].value, Decimal("0.37"))
        self.assertEqual(by_measure["variacion_anual"].value, Decimal("6.62"))
        self.assertEqual(by_measure["variacion_anual"].effective_date, date(2026, 11, 30))
        self.assertEqual(by_measure["variacion_anual"].publication_date, date(2026, 12, 7))

    def test_rejects_missing_metric(self):
        text = """
        Bogotá, 7 de diciembre de 2026.
        En el mes de noviembre de 2026, el IPC registró una variación
        de 0,37% en comparación con octubre de 2026.
        """
        with self.assertRaisesRegex(ValueError, "variación anual"):
            parse_bulletin(text, "https://www.dane.gov.co/boletin.pdf")

    def test_rejects_period_mismatch(self):
        text = """
        Bogotá, 7 de diciembre de 2026
        En el mes de noviembre de 2026, el IPC registró una variación
        de 0,37% en comparación con octubre de 2026.
        En el mes de octubre de 2026, el IPC registró una variación
        de 5,16% en comparación con octubre de 2025.
        """
        with self.assertRaisesRegex(ValueError, "mismo periodo"):
            parse_bulletin(text, "https://www.dane.gov.co/boletin.pdf")
