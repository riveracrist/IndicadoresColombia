from __future__ import annotations

import csv
import io
import logging
import os
import tempfile
from pathlib import Path
from typing import Protocol

from colombia_indicators.models import CSV_FIELDS, Observation

LOGGER = logging.getLogger(__name__)


class BlobStore(Protocol):
    def read(self, name: str) -> bytes | None: ...

    def write(self, name: str, content: bytes, mime_type: str = "text/csv") -> None: ...


class LocalStore:
    def __init__(self, directory: Path):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)

    def read(self, name: str) -> bytes | None:
        path = self.directory / name
        return path.read_bytes() if path.exists() else None

    def write(self, name: str, content: bytes, mime_type: str = "text/csv") -> None:
        path = self.directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)


class CsvRepository:
    def __init__(self, store: BlobStore, filename: str, key_fields: tuple[str, ...]):
        self.store = store
        self.filename = filename
        self.key_fields = key_fields

    def rows(self) -> list[dict[str, str]]:
        raw = self.store.read(self.filename)
        if not raw:
            return []
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig", errors="strict")))
        if tuple(reader.fieldnames or ()) != CSV_FIELDS:
            raise ValueError(f"El esquema de {self.filename} no coincide con el esquema esperado")
        result = []
        for row in reader:
            if any(not row.get(key) for key in self.key_fields):
                raise ValueError(f"Registro sin clave natural en {self.filename}")
            result.append({field: row.get(field, "") or "" for field in CSV_FIELDS})
        return result

    def upsert(self, observations: list[Observation]) -> int:
        current = self.rows()
        indexed = {self._key(row): row for row in current}
        for observation in observations:
            row = observation.to_row()
            indexed[self._key(row)] = row
        return self._save(indexed, len(observations))

    def replace_partitions(
        self,
        observations: list[Observation],
        partition_fields: tuple[str, ...],
    ) -> int:
        """Replace complete partitions while retaining unrelated rows."""
        if not observations:
            raise ValueError("No se puede reemplazar una partición con una colección vacía")
        if not partition_fields:
            raise ValueError("Se requiere al menos un campo de partición")

        replacement_partitions = {
            tuple(getattr(observation, field) for field in partition_fields)
            for observation in observations
        }
        indexed = {
            self._key(row): row
            for row in self.rows()
            if tuple(row[field] for field in partition_fields) not in replacement_partitions
        }
        for observation in observations:
            row = observation.to_row()
            indexed[self._key(row)] = row
        return self._save(indexed, len(observations))

    def _save(self, indexed: dict[tuple[str, ...], dict[str, str]], processed_count: int) -> int:
        ordered = sorted(indexed.values(), key=lambda row: tuple(row[field] for field in self.key_fields))
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=CSV_FIELDS, extrasaction="raise")
        writer.writeheader()
        writer.writerows(ordered)
        self.store.write(self.filename, output.getvalue().encode("utf-8"))
        LOGGER.info(
            "Guardado %s: %d observaciones procesadas; %d registros totales",
            self.filename,
            processed_count,
            len(ordered),
        )
        return len(ordered)

    def _key(self, row: dict[str, str]) -> tuple[str, ...]:
        return tuple(row[field] for field in self.key_fields)
