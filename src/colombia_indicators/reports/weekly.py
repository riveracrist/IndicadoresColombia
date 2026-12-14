from __future__ import annotations

import html
import logging
from datetime import date, datetime, timezone
from decimal import Decimal

from colombia_indicators.models import CSV_FIELDS
from colombia_indicators.storage.csv_store import BlobStore, CsvRepository

LOGGER = logging.getLogger(__name__)


def _as_decimal(row: dict[str, str]) -> Decimal:
    return Decimal(row["value"])


def _format_number(value: Decimal, signed: bool = False) -> str:
    sign = ("+" if value >= 0 else "-") if signed else ("-" if value < 0 else "")
    number = f"{abs(value):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{sign}{number}"


def _display_value(row: dict[str, str]) -> str:
    return _format_number(_as_decimal(row))


def _comparison(current: dict[str, str], previous: dict[str, str] | None, percentage_points: bool = False) -> str:
    if not previous:
        return "Sin periodo previo"
    old = _as_decimal(previous)
    new = _as_decimal(current)
    absolute = new - old
    if percentage_points:
        return f"{_format_number(absolute, signed=True)} puntos porcentuales"
    relative = (absolute / old * Decimal(100)) if old else None
    if relative is None:
        return f"{_format_number(absolute, signed=True)}; porcentaje no disponible (base cero)"
    return (
        f"{_format_number(absolute, signed=True)} "
        f"({_format_number(relative, signed=True)} %)"
    )


def _latest(rows: list[dict[str, str]], measure: str | None = None) -> list[dict[str, str]]:
    selected = [row for row in rows if row["validation_status"] == "validado"]
    if measure:
        selected = [row for row in selected if row["measure"] == measure]
    return sorted(selected, key=lambda row: (row["effective_date"], row["extracted_at"]))


def _row_for_period(rows: list[dict[str, str]], reference_period: str) -> dict[str, str] | None:
    return next((row for row in rows if row["reference_period"] == reference_period), None)


def render_weekly_report(
    trm_rows: list[dict[str, str]],
    action_rows: list[dict[str, str]],
    ipc_rows: list[dict[str, str]],
    generated_at: datetime | None = None,
) -> str:
    generated_at = generated_at or datetime.now(timezone.utc)
    sections: list[str] = []

    trm = _latest(trm_rows)
    if trm:
        current = trm[-1]
        previous = trm[-2] if len(trm) > 1 else None
        trm_source = "Banco de la República" if "banrep.gov.co" in current["source_url"] else "SFC"
        sections.append(
            "<section><h2>TRM</h2><p>"
            f"<strong>{_display_value(current)} {html.escape(current['unit'])}</strong> · "
            f"vigencia {html.escape(current['effective_date'])}</p>"
            f"<p>Comparación con {html.escape(previous['effective_date']) if previous else '—'}: "
            f"{html.escape(_comparison(current, previous))}</p>"
            f"<p>Fuente: <a href=\"{html.escape(current['source_url'], quote=True)}\">{trm_source}</a></p></section>"
        )
    else:
        sections.append("<section><h2>TRM</h2><p>Sin observaciones válidas almacenadas.</p></section>")

    actions = _latest(action_rows)
    action_html = ["<section><h2>Acciones</h2><table><thead><tr><th>Especie</th><th>PPP (COP)</th><th>Fecha de referencia</th><th>Variación frente a observación anterior</th><th>Fuente</th></tr></thead><tbody>"]
    instruments = sorted({row["instrument_code"] for row in actions})
    for code in instruments:
        series = [row for row in actions if row["instrument_code"] == code]
        current = series[-1]
        previous = series[-2] if len(series) > 1 else None
        action_html.append(
            "<tr>"
            f"<td>{html.escape(current['instrument_name'])} ({html.escape(code)})</td>"
            f"<td>{_display_value(current)}</td>"
            f"<td>{html.escape(current['effective_date'])}</td>"
            f"<td>{html.escape(_comparison(current, previous))}</td>"
            f"<td><a href=\"{html.escape(current['source_url'], quote=True)}\">SFC</a></td>"
            "</tr>"
        )
    if not instruments:
        action_html.append('<tr><td colspan="5">Sin observaciones válidas almacenadas.</td></tr>')
    action_html.append("</tbody></table><p>Medida: precio promedio ponderado diario reportado por la SFC; se conserva la última fecha disponible de cada semana.</p></section>")
    sections.append("".join(action_html))

    ipc_html = ["<section><h2>IPC — total nacional</h2><table><thead><tr><th>Medida</th><th>Valor</th><th>Periodo de referencia</th><th>Comparación</th><th>Fuente</th></tr></thead><tbody>"]
    for measure, label in (("variacion_mensual", "Variación mensual"), ("variacion_anual", "Variación anual")):
        series = _latest(ipc_rows, measure)
        if not series:
            ipc_html.append(f"<tr><td>{label}</td><td colspan=\"4\">Sin observaciones válidas almacenadas.</td></tr>")
            continue
        current = series[-1]
        year, month = (int(part) for part in current["reference_period"].split("-"))
        if measure == "variacion_mensual":
            prior_year, prior_month = (year - 1, 12) if month == 1 else (year, month - 1)
        else:
            prior_year, prior_month = year - 1, month
        prior_period = f"{prior_year:04d}-{prior_month:02d}"
        previous = _row_for_period(series, prior_period)
        source_label = html.escape(current["issuer"])
        ipc_html.append(
            "<tr>"
            f"<td>{label}</td><td>{_display_value(current)} %</td>"
            f"<td>{html.escape(current['reference_period'])}</td>"
            f"<td>{html.escape(_comparison(current, previous, percentage_points=True))}</td>"
            f"<td><a href=\"{html.escape(current['source_url'], quote=True)}\">{source_label}</a> · publicado {html.escape(current['publication_date'])}</td>"
            "</tr>"
        )
    ipc_html.append("</tbody></table></section>")
    sections.append("".join(ipc_html))

    stamp = generated_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Informe semanal de indicadores económicos de Colombia</title>
<style>body{{font:16px/1.55 system-ui,sans-serif;max-width:1000px;margin:2rem auto;padding:1rem;color:#17212b}}h1,h2{{color:#135b50}}table{{width:100%;border-collapse:collapse;margin:1rem 0}}th,td{{padding:.65rem;text-align:left;border:1px solid #d8e0e7}}th{{background:#f4f7f7}}.muted{{color:#52616f}}@media print{{body{{margin:0;max-width:none}}}}</style></head>
<body><header><h1>Indicadores económicos de Colombia</h1><p class="muted">Informe semanal · Generado {html.escape(stamp)}</p></header>
{''.join(sections)}<footer><p class="muted">Información descriptiva basada en publicaciones oficiales. Consulta las fechas y fuentes enlazadas antes de reutilizar los datos.</p></footer></body></html>"""


def generate_weekly_report(store: BlobStore, report_dir, generated_at: datetime | None = None) -> str:
    repositories = {
        "trm": CsvRepository(store, "trm_diaria.csv", ("indicator", "effective_date")),
        "actions": CsvRepository(
            store, "acciones_semanales.csv", ("instrument_code", "reference_period")
        ),
        "ipc": CsvRepository(
            store, "inflacion_mensual.csv", ("measure", "reference_period")
        ),
    }
    html_report = render_weekly_report(
        repositories["trm"].rows(),
        repositories["actions"].rows(),
        repositories["ipc"].rows(),
        generated_at,
    )
    generated_at = generated_at or datetime.now(timezone.utc)
    filename = f"informe_semanal_{generated_at.date().isoformat()}.html"
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / filename).write_text(html_report, encoding="utf-8")
    store.write(filename, html_report.encode("utf-8"), "text/html")
    LOGGER.info("Informe semanal generado: %s", filename)
    return filename
