import unittest
from datetime import date, datetime, timezone
from decimal import Decimal

from colombia_indicators.models import Observation
from colombia_indicators.storage.csv_store import CsvRepository, LocalStore


def make_observation(
    value: str,
    instrument_code: str = "USD/COP",
    reference_period: str = "2026-12-10",
) -> Observation:
    return Observation(
        indicator="TRM",
        measure="tasa_representativa_mercado",
        instrument_code=instrument_code,
        instrument_name="Dólar estadounidense a peso colombiano",
        publication_date=date(2026, 12, 10),
        effective_date=date(2026, 12, 10),
        value=Decimal(value),
        unit="COP por USD",
        currency="COP",
        issuer="SFC",
        source_url="https://www.superfinanciera.gov.co/",
        extracted_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
        reference_period=reference_period,
    )


class CsvRepositoryTests(unittest.TestCase):
    def test_upsert_is_idempotent_and_updates_existing_record(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as temp_dir:
            store = LocalStore(Path(temp_dir))
            repository = CsvRepository(store, "trm_diaria.csv", ("indicator", "effective_date"))
            repository.upsert([make_observation("3530.93")])
            repository.upsert([make_observation("3529.00")])
            rows = repository.rows()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["value"], "3529.00")
            self.assertEqual(rows[0]["source_url"], "https://www.superfinanciera.gov.co/")

    def test_replace_partitions_removes_stale_rows_and_keeps_other_partitions(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as temp_dir:
            store = LocalStore(Path(temp_dir))
            repository = CsvRepository(
                store,
                "acciones_semanales.csv",
                ("instrument_code", "reference_period"),
            )
            repository.upsert([
                make_observation("100", "COC04PAAO008", "2026-W01"),
                make_observation("110", "COC04PAAO008", "2026-W02"),
                make_observation("200", "COE15PAAO001", "2026-W01"),
            ])
            replacement = [make_observation("101", "COC04PAAO008", "2026-W01")]
            repository.replace_partitions(replacement, ("instrument_code",))
            repository.replace_partitions(replacement, ("instrument_code",))

            rows = repository.rows()
            self.assertEqual(
                {(row["instrument_code"], row["reference_period"], row["value"]) for row in rows},
                {
                    ("COC04PAAO008", "2026-W01", "101"),
                    ("COE15PAAO001", "2026-W01", "200"),
                },
            )
