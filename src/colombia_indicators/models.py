from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation


CSV_FIELDS = (
    "indicator",
    "measure",
    "instrument_code",
    "instrument_name",
    "publication_date",
    "effective_date",
    "value",
    "unit",
    "currency",
    "issuer",
    "source_url",
    "extracted_at",
    "reference_period",
    "validation_status",
)


@dataclass(frozen=True)
class Observation:
    indicator: str
    measure: str
    instrument_code: str
    instrument_name: str
    publication_date: date
    effective_date: date
    value: Decimal
    unit: str
    currency: str
    issuer: str
    source_url: str
    extracted_at: datetime
    reference_period: str
    validation_status: str = "validado"

    def to_row(self) -> dict[str, str]:
        row = asdict(self)
        row["publication_date"] = self.publication_date.isoformat()
        row["effective_date"] = self.effective_date.isoformat()
        row["value"] = format(self.value, "f")
        row["extracted_at"] = self.extracted_at.isoformat()
        return {key: str(row[key]) for key in CSV_FIELDS}


def decimal_value(value: object) -> Decimal:
    if isinstance(value, Decimal):
        result = value
    else:
        raw = str(value).strip().replace("\u00a0", "").replace(" ", "")
        if "," in raw and "." in raw:
            if raw.rfind(",") > raw.rfind("."):
                raw = raw.replace(".", "").replace(",", ".")
            else:
                raw = raw.replace(",", "")
        else:
            raw = raw.replace(",", ".")
        try:
            result = Decimal(raw)
        except InvalidOperation as exc:
            raise ValueError(f"Valor numérico inválido: {value!r}") from exc
    if not result.is_finite():
        raise ValueError(f"El valor debe ser finito: {value!r}")
    return result
