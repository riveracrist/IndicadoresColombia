import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import Mock, patch

from colombia_indicators.sources.trm import TRM_DATA_URL, TrmSource


SAMPLE_CSV = """DATAFLOW,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX,TIME_PERIOD,OBS_VALUE,TIME_FORMAT,OBS_STATUS,OBS_CONF,OBS_PRE_BREAK,OBS_COM,BREAKS,COLLECTION,COMPILING_ORG,DISS_ORG,DOM_SER_IDS,PUBL_ECB,PUBL_MU,PUBL_PUBLIC,UNIT_INDEX_BASE,COMPILATION,COVERAGE,DECIMALS,NAT_TITLE,SOURCE_AGENCY,SOURCE_PUB,TITLE,TITLE_COMPL,UNIT,UNIT_MULT
BANREP.CIE:DF_TRM(1.0),D,COP,USD,NR00,A,2026-12-11,3530.93,GD,A,F,,,,A,CO5,CO2,,,,,,,,2,Tasa Representativa del Mercado (TRM),CO5,,Exchange rate COP/USD,Exchange rate COP/USD,COP,0
"""


class TrmSourceTests(unittest.TestCase):
    @patch("colombia_indicators.sources.trm.make_session")
    def test_collects_and_validates_official_sdmx_csv(self, make_session):
        session = Mock()
        response = Mock()
        response.text = SAMPLE_CSV
        response.url = "https://totoro.banrep.gov.co/sdmx/rest/data/...?..."
        session.get.return_value = response
        make_session.return_value = session

        observation = TrmSource().collect(date(2026, 12, 11))

        session.get.assert_called_once_with(
            TRM_DATA_URL,
            params={
                "startPeriod": "2026-12-11",
                "endPeriod": "2026-12-11",
                "dimensionAtObservation": "TIME_PERIOD",
                "detail": "full",
                "format": "csv",
            },
            timeout=30,
        )
        response.raise_for_status.assert_called_once_with()
        session.close.assert_called_once_with()
        self.assertEqual(observation.effective_date, date(2026, 12, 11))
        self.assertEqual(observation.value, Decimal("3530.93"))
        self.assertEqual(observation.unit, "COP por USD")
        self.assertEqual(observation.source_url, response.url)
        self.assertIn("Banco de la República", observation.issuer)

    def test_rejects_non_trm_series_dimensions(self):
        invalid_csv = SAMPLE_CSV.replace(",COP,USD,NR00,A,", ",EUR,USD,NR00,A,")

        with self.assertRaisesRegex(ValueError, "CURRENCY"):
            TrmSource._parse_csv(invalid_csv, date(2026, 12, 11))

    def test_rejects_response_without_requested_date(self):
        session = Mock()
        response = Mock()
        response.text = SAMPLE_CSV
        response.url = "https://totoro.banrep.gov.co/sdmx/rest/data/..."
        session.get.return_value = response
        with patch("colombia_indicators.sources.trm.make_session", return_value=session):
            with self.assertRaisesRegex(ValueError, "0 observaciones"):
                TrmSource().collect(date(2026, 12, 12))
        session.close.assert_called_once_with()

    def test_rejects_missing_required_columns(self):
        with self.assertRaisesRegex(ValueError, "OBS_VALUE"):
            TrmSource._parse_csv(
                "TIME_PERIOD,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX\n",
                date(2026, 12, 11),
            )


if __name__ == "__main__":
    unittest.main()
