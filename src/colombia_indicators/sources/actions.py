from __future__ import annotations

import io
import logging
import re
import unicodedata
from datetime import date, datetime, timezone
from decimal import Decimal
from html import unescape
from urllib.parse import urljoin
from html.parser import HTMLParser

from colombia_indicators.http import make_session
from colombia_indicators.models import Observation, decimal_value
from colombia_indicators.sources.html import PageParser

LOGGER = logging.getLogger(__name__)
SFC_ACTIONS_ROOT = (
    "https://www.superfinanciera.gov.co/info/superfinancierav8/media/"
    "MercadoAccionario/Precios/Diarios/"
)
SFC_ACTIONS_INDEX = urljoin(SFC_ACTIONS_ROOT, "ppal_promedios.htm")
ISSUER = "Superintendencia Financiera de Colombia"

ACTION_SPECS = {
    "Ecopetrol": {
        "code": "COC04PAAO008",
        "page": "d_coc04paao008.htm",
    },
    "Grupo Nutresa": {
        "code": "COT04PAAO003",
        "page": "d_cot04paao003.htm",
    },
    "Grupo ISA": {
        "code": "COE15PAAO001",
        "page": "d_coe15paao001.htm",
    },
}


def _fold(value: object) -> str:
    raw = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(char for char in raw if not unicodedata.combining(char)).upper().strip()


def _as_date(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value is None:
        return None
    raw = str(value).strip()
    if not raw or raw.lower() == "nan":
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%y"):
        try:
            return datetime.strptime(raw[:10], fmt).date()
        except ValueError:
            continue
    return None


def _same_displayed_price(left: Decimal, right: Decimal) -> bool:
    """Compare prices at the two decimal places shown by SFC detail pages."""
    return left.quantize(Decimal("0.01")) == right.quantize(Decimal("0.01"))


def _parse_table_rows(table_rows: list[list[object]]) -> list[tuple[date, Decimal]]:
    header_index = None
    date_col = None
    price_col = None
    volume_col = None
    for index, row in enumerate(table_rows):
        labels = [_fold(cell) for cell in row]
        date_candidates = [
            i for i, label in enumerate(labels)
            if "FECHA" in label or "FC_OPER" in label
        ]
        price_candidates = [
            i for i, label in enumerate(labels)
            if "PONDERADO" in label
        ]
        if date_candidates and price_candidates:
            header_index = index
            date_col = date_candidates[0]
            price_col = price_candidates[0]
            volume_candidates = [
                i for i, label in enumerate(labels)
                if "VR_TRANSADO" in label or "VOLUMEN" in label
            ]
            volume_col = volume_candidates[0] if volume_candidates else None
            break
    if header_index is None or date_col is None or price_col is None:
        return []
    observations: list[tuple[date, Decimal]] = []
    for row in table_rows[header_index + 1 :]:
        if max(date_col, price_col) >= len(row):
            continue
        effective_date = _as_date(row[date_col])
        if effective_date is None:
            continue
        try:
            value = decimal_value(row[price_col])
        except ValueError:
            continue
        if volume_col is not None:
            if volume_col >= len(row):
                continue
            try:
                volume = decimal_value(row[volume_col])
            except ValueError:
                continue
            # SFC carries the last price forward on dates without negotiation.
            if volume <= 0:
                continue
        if value > 0:
            observations.append((effective_date, value))
    return observations


class _TableRowsParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[str]]] = []
        self._in_table = False
        self._in_row = False
        self._in_cell = False
        self._table: list[list[str]] = []
        self._row: list[str] = []
        self._cell: list[str] = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "table":
            self._in_table = True
            self._table = []
        elif tag == "tr" and self._in_table:
            self._in_row = True
            self._row = []
        elif tag in {"td", "th"} and self._in_row:
            self._in_cell = True
            self._cell = []

    def handle_data(self, data):
        if self._in_cell:
            self._cell.append(data)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in {"td", "th"} and self._in_cell:
            self._row.append(" ".join(" ".join(self._cell).split()))
            self._in_cell = False
        elif tag == "tr" and self._in_row:
            if self._row:
                self._table.append(self._row)
            self._in_row = False
        elif tag == "table" and self._in_table:
            self.tables.append(self._table)
            self._in_table = False


def _parse_current_quote(html: str) -> tuple[date, Decimal]:
    parser = _TableRowsParser()
    parser.feed(html)
    text = _fold(unescape(re.sub(r"<[^>]+>", " ", html)))
    last_operation_match = re.search(
        r"fecha\s+de\s+la\s+ultima\s+operacion\s*:\s*(\d{2}/\d{2}/\d{4})",
        text,
        flags=re.IGNORECASE,
    )
    if not last_operation_match:
        raise ValueError("La ficha SFC no informa la fecha de la última operación")
    last_operation = _as_date(last_operation_match.group(1))
    if last_operation is None:
        raise ValueError("La fecha de última operación de SFC no se pudo interpretar")
    for table in parser.tables:
        for index, row in enumerate(table):
            labels = [_fold(cell) for cell in row]
            price_cols = [i for i, label in enumerate(labels) if "PROMEDIO PONDERADO" in label]
            if not price_cols:
                continue
            price_col = price_cols[0]
            for value_row in table[index + 1 :]:
                if price_col >= len(value_row):
                    continue
                candidate = value_row[price_col].strip()
                if _as_date(candidate):
                    continue
                try:
                    value = decimal_value(candidate)
                except ValueError:
                    continue
                if value > 0:
                    return last_operation, value
    raise ValueError("La ficha SFC no contiene un precio promedio ponderado reconocible")


def _year_url(detail_url: str, label: str, fallback: str) -> str:
    response = make_session().get(detail_url, timeout=30)
    response.raise_for_status()
    parser = PageParser()
    parser.feed(response.text)
    expected = _fold(label)
    for anchor, href in parser.links:
        if _fold(anchor) == expected:
            return urljoin(detail_url, href.strip())
    return urljoin(SFC_ACTIONS_ROOT, fallback)


def _read_series(content: bytes) -> list[tuple[date, Decimal]]:
    import pandas as pd

    workbook = pd.ExcelFile(io.BytesIO(content), engine="xlrd")
    observations: list[tuple[date, Decimal]] = []
    try:
        for sheet in workbook.sheet_names:
            frame = pd.read_excel(workbook, sheet_name=sheet, header=None, dtype=object)
            observations.extend(_parse_table_rows(frame.values.tolist()))
    finally:
        workbook.close()
    deduplicated = {effective_date: value for effective_date, value in observations}
    if not deduplicated:
        raise ValueError("No se encontraron columnas de fecha y precio promedio ponderado en el XLS")
    return sorted(deduplicated.items())


class ActionsSource:
    issuer = "Superintendencia Financiera de Colombia"

    def __init__(self, timeout_seconds: int = 30):
        self.session = make_session()
        self.timeout_seconds = timeout_seconds

    def collect(self, today: date | None = None) -> list[Observation]:
        today = today or date.today()
        results: list[Observation] = []
        for name, spec in ACTION_SPECS.items():
            detail_url = urljoin(SFC_ACTIONS_ROOT, spec["page"])
            current_name = f"{spec['code'].lower()}_{today.year}.xls"
            current_url = _year_url(detail_url, "Año actual", current_name)
            prior_url = _year_url(detail_url, "Años anteriores", f"{spec['code'].lower()}_ant.xls")
            series: dict[date, tuple[Decimal, str]] = {}
            for source_url, optional in ((prior_url, True), (current_url, False)):
                response = self.session.get(source_url, timeout=self.timeout_seconds)
                if response.status_code == 404 and optional:
                    LOGGER.info("No hay serie histórica anterior para %s", name)
                    continue
                response.raise_for_status()
                for effective_date, value in _read_series(response.content):
                    if effective_date <= today:
                        series[effective_date] = (value, source_url)
            detail_response = self.session.get(detail_url, timeout=self.timeout_seconds)
            detail_response.raise_for_status()
            last_operation, latest_value = _parse_current_quote(detail_response.text)
            if last_operation > today:
                raise ValueError(f"La fecha de operación futura de {name} no es válida")
            # The SFC may carry a prior price forward on non-trading days. The individual
            # issuer page usually exposes the actual last operation date. However, that page
            # can lag the annual XLS, so it must not truncate a newer official series row.
            latest_series_date = max(series, default=None)
            if latest_series_date is not None and latest_series_date > last_operation:
                LOGGER.warning(
                    "La ficha SFC de %s está desactualizada: última operación %s, "
                    "pero el XLS llega hasta %s; se conserva la serie XLS",
                    name,
                    last_operation,
                    latest_series_date,
                )
            else:
                xls_quote = series.get(last_operation)
                latest_source_url = detail_url
                if xls_quote is not None:
                    if _same_displayed_price(xls_quote[0], latest_value):
                        # The detail page rounds to cents; retain the more precise XLS value.
                        latest_value, latest_source_url = xls_quote
                    else:
                        LOGGER.warning(
                            "La ficha SFC y el XLS discrepan para %s en %s "
                            "(ficha=%s, XLS=%s); se conserva el valor de la ficha",
                            name,
                            last_operation,
                            latest_value,
                            xls_quote[0],
                        )
                # Drop carried-forward XLS values after the last actual operation.
                series = {day: item for day, item in series.items() if day <= last_operation}
                series[last_operation] = (latest_value, latest_source_url)
            if not series:
                raise ValueError(f"La SFC no devolvió observaciones para {name}")
            latest_by_week: dict[tuple[int, int], tuple[date, Decimal, str]] = {}
            for effective_date, (value, source_url) in sorted(series.items()):
                iso = effective_date.isocalendar()
                latest_by_week[(iso.year, iso.week)] = (effective_date, value, source_url)
            now = datetime.now(timezone.utc)
            for (year, week), (effective_date, value, source_url) in sorted(latest_by_week.items()):
                results.append(
                    Observation(
                        indicator="ACCION",
                        measure="precio_promedio_ponderado_diario",
                        instrument_code=spec["code"],
                        instrument_name=name,
                        publication_date=effective_date,
                        effective_date=effective_date,
                        value=value,
                        unit="COP por acción",
                        currency="COP",
                        issuer=self.issuer,
                        source_url=source_url,
                        extracted_at=now,
                        reference_period=f"{year}-W{week:02d}",
                    )
                )
            LOGGER.info("SFC devolvió %d semanas para %s", len(latest_by_week), name)
        return results
