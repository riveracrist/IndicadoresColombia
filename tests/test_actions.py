import unittest
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import Mock, patch

from colombia_indicators.sources.actions import ActionsSource
from colombia_indicators.sources.actions import (
    ACTION_SPECS,
    _parse_current_quote,
    _parse_table_rows,
    _same_displayed_price,
)


class ActionSeriesParserTests(unittest.TestCase):
    def test_sfc_detail_rounding_matches_precise_xls_value(self):
        self.assertTrue(_same_displayed_price(Decimal("319530.68877551"), Decimal("319530.69")))
        self.assertFalse(_same_displayed_price(Decimal("319530.68"), Decimal("319530.69")))

    def test_parses_sfc_historical_xls_headers(self):
        rows = [
            ["cd_titulo", "fc_oper", "pr_ponderado", "vr_transado"],
            ["COC04PAAO008", "26/07/2007", 1, 1],
            ["COC04PAAO008", "27/07/2007", 12.5, 500],
        ]
        self.assertEqual(
            _parse_table_rows(rows),
            [
                (date(2007, 7, 26), Decimal("1")),
                (date(2007, 7, 27), Decimal("12.5")),
            ],
        )

    def test_parses_official_date_and_weighted_average_columns(self):
        rows = [
            ["Serie histórica", None, None],
            ["Fecha", "Promedio ponderado", "Volumen"],
            [datetime(2026, 12, 10), 2225.27, 100],
            [datetime(2026, 12, 11), 2230.50, 200],
        ]
        observations = _parse_table_rows(rows)
        self.assertEqual(
            observations,
            [
                (date(2026, 12, 10), Decimal("2225.27")),
                (date(2026, 12, 11), Decimal("2230.5")),
            ],
        )

    def test_ignores_prices_carried_forward_on_zero_volume_dates(self):
        rows = [
            ["cd_titulo", "fc_oper", "pr_ponderado", "vr_transado"],
            ["COT04PAAO003", "03/12/2026", 318966.77, 79103760],
            ["COT04PAAO003", "04/12/2026", 319530.69, 250512060],
            ["COT04PAAO003", "07/12/2026", 319530.69, 0],
            ["COT04PAAO003", "10/12/2026", 319530.69, 0],
        ]
        self.assertEqual(
            _parse_table_rows(rows),
            [
                (date(2026, 12, 3), Decimal("318966.77")),
                (date(2026, 12, 4), Decimal("319530.69")),
            ],
        )

    def test_action_codes_point_to_the_official_issuer_series(self):
        self.assertEqual(ACTION_SPECS["Ecopetrol"]["code"], "COC04PAAO008")
        self.assertEqual(ACTION_SPECS["Grupo Nutresa"]["code"], "COT04PAAO003")
        self.assertEqual(ACTION_SPECS["Grupo ISA"]["code"], "COE15PAAO001")

    def test_current_quote_uses_sfc_last_operation_date(self):
        page = """
        <p>Fecha
   de la &uacute;ltima operaci&oacute;n : 10/12/2026</p>
        <table>
          <tr><td>PROMEDIO PONDERADO</td><td>MAX</td><td>MIN</td></tr>
          <tr><td>10/12/2026</td><td>15/10/2026</td><td>07/12/2026</td></tr>
          <tr><td>2,225.27</td><td>2,832.97</td><td>2,204.59</td></tr>
        </table>
        """
        self.assertEqual(
            _parse_current_quote(page),
            (date(2026, 12, 10), Decimal("2225.27")),
        )


class ActionCollectorTests(unittest.TestCase):
    def test_stale_detail_page_does_not_discard_newer_xls_observation(self):
        historical_response = Mock(status_code=200, content=b"historical", text="")
        current_response = Mock(status_code=200, content=b"current", text="")
        detail_response = Mock(
            status_code=200,
            content=b"",
            text="""
                <p>Fecha de la ultima operacion : 03/12/2026</p>
                <table>
                  <tr><td>PROMEDIO PONDERADO</td><td>MAX</td><td>MIN</td></tr>
                  <tr><td>03/12/2026</td><td>20/10/2026</td><td>22/10/2026</td></tr>
                  <tr><td>318,966.77</td><td>338,000.00</td><td>308,828.71</td></tr>
                </table>
            """,
        )
        for response in (historical_response, current_response, detail_response):
            response.raise_for_status.return_value = None

        source = ActionsSource()
        source.session = Mock()
        source.session.get.side_effect = [
            historical_response,
            current_response,
            detail_response,
        ]
        with (
            patch(
                "colombia_indicators.sources.actions.ACTION_SPECS",
                {"Grupo Nutresa": {"code": "COT04PAAO003", "page": "nutresa.htm"}},
            ),
            patch(
                "colombia_indicators.sources.actions._year_url",
                side_effect=["nutresa_2026.xls", "nutresa_ant.xls"],
            ),
            patch(
                "colombia_indicators.sources.actions._read_series",
                side_effect=[
                    [(date(2026, 12, 3), Decimal("318966.77"))],
                    [(date(2026, 12, 4), Decimal("319530.69"))],
                ],
            ),
        ):
            observations = source.collect(today=date(2026, 12, 13))

        self.assertEqual(len(observations), 1)
        self.assertEqual(observations[0].effective_date, date(2026, 12, 4))
        self.assertEqual(observations[0].value, Decimal("319530.69"))
        self.assertEqual(observations[0].source_url, "nutresa_2026.xls")

    def test_detail_page_value_wins_when_xls_disagrees_on_same_date(self):
        historical_response = Mock(status_code=200, content=b"historical", text="")
        current_response = Mock(status_code=200, content=b"current", text="")
        detail_response = Mock(
            status_code=200,
            content=b"",
            text="""
                <p>Fecha de la ultima operacion : 03/12/2026</p>
                <table>
                  <tr><td>PROMEDIO PONDERADO</td><td>MAX</td><td>MIN</td></tr>
                  <tr><td>03/12/2026</td><td>20/10/2026</td><td>22/10/2026</td></tr>
                  <tr><td>318,966.77</td><td>338,000.00</td><td>308,828.71</td></tr>
                </table>
            """,
        )
        for response in (historical_response, current_response, detail_response):
            response.raise_for_status.return_value = None

        source = ActionsSource()
        source.session = Mock()
        source.session.get.side_effect = [
            historical_response,
            current_response,
            detail_response,
        ]
        with (
            patch(
                "colombia_indicators.sources.actions.ACTION_SPECS",
                {"Grupo Nutresa": {"code": "COT04PAAO003", "page": "nutresa.htm"}},
            ),
            patch(
                "colombia_indicators.sources.actions._year_url",
                side_effect=["nutresa_2026.xls", "nutresa_ant.xls"],
            ),
            patch(
                "colombia_indicators.sources.actions._read_series",
                side_effect=[
                    [],
                    [(date(2026, 12, 3), Decimal("319530.69"))],
                ],
            ),
        ):
            observations = source.collect(today=date(2026, 12, 13))

        self.assertEqual(len(observations), 1)
        self.assertEqual(observations[0].effective_date, date(2026, 12, 3))
        self.assertEqual(observations[0].value, Decimal("318966.77"))
        self.assertEqual(observations[0].source_url.rsplit("/", 1)[-1], "nutresa.htm")
