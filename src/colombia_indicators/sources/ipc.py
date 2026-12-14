from __future__ import annotations

import calendar
import io
import logging
import posixpath
import re
import unicodedata
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urljoin, urlparse
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from colombia_indicators.http import make_session
from colombia_indicators.models import Observation, decimal_value
from colombia_indicators.sources.html import PageParser

LOGGER = logging.getLogger(__name__)
DANE_IPC_URL = (
    "https://www.dane.gov.co/index.php/estadisticas-por-tema/precios-y-costos/"
    "indice-de-precios-al-consumidor-ipc/ipc-informacion-tecnica"
)
DANE_IPC_HISTORY_START = "2025-01"
DANE_IPC_VARIATIONS_URL = (
    "https://www.dane.gov.co/files/operaciones/IPC/nov2026/"
    "anex-IPC-Variacion-nov2026.xlsx"
)
DANE_IPC_ARCHIVE_ROOT = "https://www.dane.gov.co/files/operaciones/IPC/"
DANE_ISSUER = "Departamento Administrativo Nacional de Estadística"
MONTH_SLUGS = {
    1: "ene", 2: "feb", 3: "mar", 4: "abr", 5: "may", 6: "jun",
    7: "jul", 8: "ago", 9: "sep", 10: "oct", 11: "nov", 12: "dic",
}
MONTHS = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}
MONTH_NAMES = "enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre"
NUMBER = r"([0-9]+(?:[.,][0-9]+)?)"


def _fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(char for char in normalized if not unicodedata.combining(char)).lower()


def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def _annual_total_from_table(normalized_text: str) -> tuple[int, Decimal] | None:
    """Fallback for DANE PDFs whose annual summary sentence is not extracted."""
    annual_heading = re.search(r"\b3\.\s*resultado anual\b", normalized_text)
    if not annual_heading:
        return None
    section = normalized_text[annual_heading.end():]
    period_match = re.search(
        rf"en el mes de ({MONTH_NAMES}) de (\d{{4}})", section
    )
    table_start = re.search(r"cuadro\s*5\b", section)
    if not period_match or not table_start:
        return None
    table_end = re.search(r"cuadro\s*6\b", section[table_start.end():])
    table = section[table_start.end():]
    if table_end:
        table = table[:table_end.start()]
    number_pattern = r"(-?[0-9]+(?:[.,][0-9]+)?)"
    total_pattern = re.compile(
        rf"\btotal\s+{number_pattern}\s+{number_pattern}\s+"
        rf"{number_pattern}\s+{number_pattern}\s+{number_pattern}\b"
    )
    total_match = total_pattern.search(table)
    if not total_match:
        return None
    month = MONTHS[period_match.group(1)]
    year = int(period_match.group(2))
    # Cuadro 5 columns: weight, previous-year rate/contribution, current-year rate/contribution.
    current_annual_rate = decimal_value(total_match.group(4))
    return year * 100 + month, current_annual_rate


def _column_number(cell_reference: str) -> int:
    letters = re.match(r"[A-Z]+", cell_reference.upper())
    if not letters:
        raise ValueError(f"Referencia de celda XLSX inválida: {cell_reference}")
    number = 0
    for char in letters.group(0):
        number = number * 26 + ord(char) - ord("A") + 1
    return number


def _xlsx_text(cell: ElementTree.Element, shared_strings: list[str], namespace: dict[str, str]) -> str:
    cell_type = cell.attrib.get("t")
    if cell_type == "inlineStr":
        return "".join(part.text or "" for part in cell.findall(".//m:t", namespace)).strip()
    value = cell.find("m:v", namespace)
    if value is None or value.text is None:
        return ""
    if cell_type == "s":
        try:
            return shared_strings[int(value.text)]
        except (ValueError, IndexError) as exc:
            raise ValueError("Índice de texto compartido inválido en XLSX") from exc
    return value.text.strip()


def parse_monthly_variation_xlsx(
    content: bytes,
    source_url: str,
    extracted_at: datetime | None = None,
) -> list[Observation]:
    """Read DANE's VarNal workbook and return total national monthly rates."""
    namespace = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    rel_namespace = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}
    document_namespace = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    try:
        workbook = ZipFile(io.BytesIO(content))
    except BadZipFile as exc:
        raise ValueError("El archivo de variaciones IPC no es un XLSX válido") from exc

    with workbook:
        names = set(workbook.namelist())
        required = {"xl/workbook.xml", "xl/_rels/workbook.xml.rels", "xl/sharedStrings.xml"}
        if not required.issubset(names):
            raise ValueError("El XLSX DANE no contiene los componentes esperados")
        book_root = ElementTree.fromstring(workbook.read("xl/workbook.xml"))
        sheets = book_root.findall("m:sheets/m:sheet", namespace)
        sheet = next((item for item in sheets if item.attrib.get("name") == "VarNal"), None)
        if sheet is None:
            raise ValueError("No se encontró la hoja VarNal del IPC nacional")
        relation_id = sheet.attrib.get(f"{{{document_namespace}}}id")
        relationships = ElementTree.fromstring(workbook.read("xl/_rels/workbook.xml.rels"))
        relation = next(
            (item for item in relationships if item.attrib.get("Id") == relation_id), None
        )
        if relation is None:
            raise ValueError("No se encontró la hoja VarNal dentro del libro XLSX")
        target = relation.attrib.get("Target", "")
        worksheet_path = (
            posixpath.normpath(target.lstrip("/"))
            if target.startswith("/")
            else posixpath.normpath(posixpath.join("xl", target))
        )
        if worksheet_path not in names:
            raise ValueError("La hoja VarNal apunta a un recurso inexistente")

        shared_root = ElementTree.fromstring(workbook.read("xl/sharedStrings.xml"))
        shared_strings = [
            "".join(part.text or "" for part in item.findall(".//m:t", namespace))
            for item in shared_root.findall("m:si", namespace)
        ]
        sheet_root = ElementTree.fromstring(workbook.read(worksheet_path))
        rows: dict[int, dict[int, str]] = {}
        for row in sheet_root.findall(".//m:sheetData/m:row", namespace):
            row_number = int(row.attrib["r"])
            values = {}
            for cell in row.findall("m:c", namespace):
                values[_column_number(cell.attrib.get("r", ""))] = _xlsx_text(
                    cell, shared_strings, namespace
                )
            rows[row_number] = values

    title = _fold(rows.get(3, {}).get(1, ""))
    if "indice de precios al consumidor" not in title:
        raise ValueError("El XLSX no identifica la serie del IPC total nacional")

    header_row = next(
        (number for number, row in rows.items() if _fold(row.get(1, "")) == "mes"),
        None,
    )
    if header_row is None:
        raise ValueError("No se encontró el encabezado Mes en el XLSX DANE")
    year_columns: dict[int, int] = {}
    for column, value in rows[header_row].items():
        if column == 1:
            continue
        if re.fullmatch(r"20\d{2}", value):
            year_columns[column] = int(value)
    if not year_columns:
        raise ValueError("No se encontraron años en el encabezado del XLSX DANE")

    metadata = " ".join(value for value in rows.get(6, {}).values() if value)
    latest_match = re.search(r"ano\s+(\d{4})\s*,?\s*mes\s+(\d{1,2})", _fold(metadata))
    if not latest_match:
        raise ValueError("No se pudo identificar el último período del XLSX DANE")
    latest_period = (int(latest_match.group(1)), int(latest_match.group(2)))

    update_text = " ".join(value for row in rows.values() for value in row.values() if value)
    update_match = re.search(
        rf"actualizado el (\d{{1,2}}) de ({MONTH_NAMES}) de (\d{{4}})",
        _fold(update_text),
    )
    if not update_match:
        raise ValueError("No se identificó la fecha de actualización del XLSX DANE")
    publication_date = date(
        int(update_match.group(3)),
        MONTHS[update_match.group(2)],
        int(update_match.group(1)),
    )

    now = extracted_at or datetime.now(timezone.utc)
    observations: list[Observation] = []
    for row in rows.values():
        month_name = _fold(row.get(1, ""))
        month = MONTHS.get(month_name)
        if month is None:
            continue
        for column, year in year_columns.items():
            if (year, month) > latest_period:
                continue
            raw_value = row.get(column, "")
            if not raw_value:
                continue
            value = decimal_value(raw_value).quantize(Decimal("0.01"))
            observations.append(
                Observation(
                    indicator="IPC",
                    measure="variacion_mensual",
                    instrument_code="IPC_TOTAL_NACIONAL",
                    instrument_name="IPC total nacional",
                    publication_date=publication_date,
                    effective_date=_month_end(year, month),
                    value=value,
                    unit="porcentaje",
                    currency="",
                    issuer=DANE_ISSUER,
                    source_url=source_url,
                    extracted_at=now,
                    reference_period=f"{year:04d}-{month:02d}",
                )
            )
    if not observations:
        raise ValueError("El XLSX DANE no contiene variaciones mensuales utilizables")
    found_periods = {item.reference_period for item in observations}
    if f"{latest_period[0]:04d}-{latest_period[1]:02d}" not in found_periods:
        raise ValueError("El período más reciente indicado por DANE no está en la serie mensual")
    return sorted(observations, key=lambda item: item.reference_period)


def parse_bulletin(
    text: str,
    source_url: str,
    extracted_at: datetime | None = None,
    required_measures: tuple[str, ...] = ("variacion_mensual", "variacion_anual"),
) -> list[Observation]:
    normalized = re.sub(r"\s+", " ", _fold(text))
    publication_match = re.search(
        rf"bogota\s*,?\s*(\d{{1,2}})\s+de\s+({MONTH_NAMES})\s+de\s+(\d{{4}})",
        normalized,
    )
    if not publication_match:
        raise ValueError("No se identificó la fecha de publicación del boletín técnico DANE")
    publication_date = date(
        int(publication_match.group(3)),
        MONTHS[publication_match.group(2)],
        int(publication_match.group(1)),
    )
    metric_periods: dict[str, tuple[int, Decimal]] = {}

    pattern = (
        rf"en el mes de ({MONTH_NAMES}) de (\d{{4}}),?\s+"
        rf"el ipc registro una variacion de {NUMBER}\s*%\s+"
        rf"en comparacion con ({MONTH_NAMES}) de (\d{{4}})"
    )

    for match in re.finditer(pattern, normalized, flags=re.IGNORECASE):
        reference_month = MONTHS[match.group(1)]
        reference_year = int(match.group(2))
        value = decimal_value(match.group(3))
        comparison_month = MONTHS[match.group(4)]
        comparison_year = int(match.group(5))

        previous_month = 12 if reference_month == 1 else reference_month - 1
        previous_month_year = reference_year - 1 if reference_month == 1 else reference_year

        if (comparison_year, comparison_month) == (previous_month_year, previous_month):
            measure = "variacion_mensual"
        elif (comparison_year, comparison_month) == (reference_year - 1, reference_month):
            measure = "variacion_anual"
        else:
            continue

        year_month = reference_year * 100 + reference_month
        metric_periods[measure] = (year_month, value)

    if "variacion_anual" not in metric_periods:
        table_rate = _annual_total_from_table(normalized)
        if table_rate is not None:
            metric_periods["variacion_anual"] = table_rate

    measure_labels = {"variacion_mensual": "mensual", "variacion_anual": "anual"}
    for measure in required_measures:
        if measure not in measure_labels:
            raise ValueError(f"Medida IPC no reconocida: {measure}")
        if measure not in metric_periods:
            raise ValueError(
                f"No se encontró la variación {measure_labels[measure]} del IPC en el boletín"
            )

    periods = {period for period, _ in metric_periods.values()}
    if len(periods) != 1:
        raise ValueError("Las cifras mensual y anual del boletín no corresponden al mismo periodo")
    year_month = periods.pop()
    year, month = divmod(year_month, 100)
    effective_date = _month_end(year, month)
    now = extracted_at or datetime.now(timezone.utc)
    return [
        Observation(
            indicator="IPC",
            measure=measure,
            instrument_code="IPC_TOTAL_NACIONAL",
            instrument_name="IPC total nacional",
            publication_date=publication_date,
            effective_date=effective_date,
            value=value,
            unit="porcentaje",
            currency="",
            issuer=DANE_ISSUER,
            source_url=source_url,
            extracted_at=now,
            reference_period=f"{year:04d}-{month:02d}",
        )
        for measure, (_, value) in metric_periods.items()
    ]


class IpcSource:
    issuer = DANE_ISSUER

    def __init__(self, timeout_seconds: int = 30):
        self.session = make_session()
        self.timeout_seconds = timeout_seconds

    def collect(self) -> list[Observation]:
        from pypdf import PdfReader

        page = self.session.get(DANE_IPC_URL, timeout=self.timeout_seconds)
        page.raise_for_status()
        parser = PageParser()
        parser.feed(page.text)
        bulletin_links = [
            href
            for _, href in parser.links
            if urlparse(href).path.rsplit("/", 1)[-1].lower().startswith("bol-ipc-")
            and urlparse(href).path.lower().endswith(".pdf")
        ]
        if not bulletin_links:
            raise ValueError("No se encontró un enlace al boletín técnico PDF del IPC en DANE")
        bulletin_url = urljoin(DANE_IPC_URL, bulletin_links[0])
        if urlparse(bulletin_url).hostname not in {"www.dane.gov.co", "dane.gov.co"}:
            raise ValueError("El boletín seleccionado no pertenece al dominio oficial del DANE")
        response = self.session.get(bulletin_url, timeout=self.timeout_seconds)
        response.raise_for_status()
        reader = PdfReader(io.BytesIO(response.content), strict=False)
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
        observations = parse_bulletin(text, bulletin_url)
        LOGGER.info("DANE publicó %s observaciones IPC desde %s", len(observations), bulletin_url)
        return observations

    def collect_backfill(self, variation_xlsx_path: Path) -> list[Observation]:
        """Build monthly history from DANE's XLSX and exact annual rates from bulletins."""
        from pypdf import PdfReader

        if not variation_xlsx_path.is_file():
            raise FileNotFoundError(
                f"No se encontró el anexo histórico DANE: {variation_xlsx_path}"
            )
        monthly_observations = parse_monthly_variation_xlsx(
            variation_xlsx_path.read_bytes(), DANE_IPC_VARIATIONS_URL
        )
        latest_period = max(item.reference_period for item in monthly_observations)
        latest_year, latest_month = (int(part) for part in latest_period.split("-"))
        start_year, start_month = (int(part) for part in DANE_IPC_HISTORY_START.split("-"))
        annual_observations: list[Observation] = []
        year, month = start_year, start_month
        while (year, month) <= (latest_year, latest_month):
            slug = MONTH_SLUGS[month]
            filename = f"bol-IPC-{slug}{year}.pdf"
            bulletin_url = urljoin(DANE_IPC_ARCHIVE_ROOT, f"{slug}{year}/{filename}")
            if urlparse(bulletin_url).hostname not in {"www.dane.gov.co", "dane.gov.co"}:
                raise ValueError("El boletín seleccionado no pertenece al dominio oficial del DANE")
            response = self.session.get(bulletin_url, timeout=self.timeout_seconds)
            response.raise_for_status()
            reader = PdfReader(io.BytesIO(response.content), strict=False)
            text = "\n".join((page.extract_text() or "") for page in reader.pages)
            expected_period = f"{year:04d}-{month:02d}"
            try:
                bulletin_observations = parse_bulletin(
                    text,
                    bulletin_url,
                    required_measures=("variacion_anual",),
                )
            except ValueError as exc:
                raise ValueError(
                    f"No se pudo extraer la variación anual IPC {expected_period} "
                    f"desde {bulletin_url}: {exc}"
                ) from exc
            annual = [
                item for item in bulletin_observations
                if item.measure == "variacion_anual" and item.reference_period == expected_period
            ]
            if len(annual) != 1:
                raise ValueError(
                    f"El boletín DANE de {expected_period} no produjo una variación anual única"
                )
            annual_observations.extend(annual)
            if month == 12:
                year, month = year + 1, 1
            else:
                month += 1

        LOGGER.info(
            "Backfill IPC validado: %d variaciones mensuales y %d anuales (%s a %s)",
            len(monthly_observations),
            len(annual_observations),
            DANE_IPC_HISTORY_START,
            latest_period,
        )
        return monthly_observations + annual_observations
