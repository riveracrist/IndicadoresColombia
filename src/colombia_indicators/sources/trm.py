from __future__ import annotations

import csv
import io
import logging
from datetime import date, datetime, timezone
from decimal import Decimal

from colombia_indicators.http import make_session
from colombia_indicators.models import Observation, decimal_value

LOGGER = logging.getLogger(__name__)
SDMX_BASE_URL = "https://totoro.banrep.gov.co/sdmx/rest/"
TRM_DATA_URL = f"{SDMX_BASE_URL}data/BANREP.CIE,DF_TRM,1.0/"
ISSUER = (
    "Banco de la República (serie TRM calculada y certificada por la "
    "Superintendencia Financiera de Colombia)"
)
EXPECTED_DIMENSIONS = {
    "FREQ": "D",
    "CURRENCY": "COP",
    "CURRENCY_DENOM": "USD",
    "EXR_TYPE": "NR00",
    "EXR_SUFFIX": "A",
}
REQUIRED_COLUMNS = {
    "TIME_PERIOD",
    "OBS_VALUE",
    *EXPECTED_DIMENSIONS,
}


class TrmSource:
    issuer = ISSUER

    def __init__(self, timeout_seconds: int = 30):
        self.timeout_seconds = timeout_seconds

    def collect(self, requested_date: date | None = None) -> Observation:
        requested_date = requested_date or date.today()
        params = {
            "startPeriod": requested_date.isoformat(),
            "endPeriod": requested_date.isoformat(),
            "dimensionAtObservation": "TIME_PERIOD",
            "detail": "full",
            "format": "csv",
        }
        session = make_session()
        try:
            response = session.get(
                TRM_DATA_URL, params=params, timeout=self.timeout_seconds
            )
            response.raise_for_status()
            rows = self._parse_csv(response.text, requested_date)
            if len(rows) != 1:
                raise ValueError(
                    f"BanRep devolvió {len(rows)} observaciones TRM para "
                    f"{requested_date}; se esperaba exactamente una"
                )
            row = rows[0]
            source_url = response.url
        finally:
            session.close()

        value = decimal_value(row["OBS_VALUE"])
        if value <= Decimal("0"):
            raise ValueError("BanRep devolvió un valor TRM no positivo")
        observed_date = date.fromisoformat(row["TIME_PERIOD"])
        extracted_at = datetime.now(timezone.utc)
        LOGGER.info("TRM BanRep obtenida para vigencia %s", observed_date.isoformat())
        return Observation(
            indicator="TRM",
            measure="tasa_representativa_mercado",
            instrument_code="USD/COP",
            instrument_name="Dólar estadounidense a peso colombiano",
            publication_date=observed_date,
            effective_date=observed_date,
            value=value,
            unit="COP por USD",
            currency="COP",
            issuer=self.issuer,
            source_url=source_url,
            extracted_at=extracted_at,
            reference_period=observed_date.isoformat(),
        )

    @staticmethod
    def _parse_csv(content: str, requested_date: date) -> list[dict[str, str]]:
        reader = csv.DictReader(io.StringIO(content))
        columns = set(reader.fieldnames or ())
        missing = REQUIRED_COLUMNS - columns
        if missing:
            raise ValueError(
                "La respuesta CSV de BanRep no contiene las columnas requeridas: "
                + ", ".join(sorted(missing))
            )

        matches: list[dict[str, str]] = []
        for raw_row in reader:
            row = {key: (value or "").strip() for key, value in raw_row.items() if key}
            if row.get("TIME_PERIOD") != requested_date.isoformat():
                continue
            for dimension, expected in EXPECTED_DIMENSIONS.items():
                if row.get(dimension) != expected:
                    raise ValueError(
                        f"La dimensión SDMX {dimension} no corresponde a la serie TRM "
                        f"esperada: {row.get(dimension)!r}"
                    )
            if not row.get("OBS_VALUE"):
                raise ValueError("La observación SDMX no tiene OBS_VALUE")
            matches.append(row)
        return matches
