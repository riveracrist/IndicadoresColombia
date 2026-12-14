from __future__ import annotations

import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo

from colombia_indicators.config import Settings
from colombia_indicators.sources.actions import ActionsSource
from colombia_indicators.sources.ipc import IpcSource
from colombia_indicators.sources.trm import TrmSource
from colombia_indicators.storage.csv_store import CsvRepository, LocalStore
from colombia_indicators.storage.drive import GoogleDriveStore
from colombia_indicators.storage.oauth import load_user_credentials

LOGGER = logging.getLogger(__name__)
BOGOTA = ZoneInfo("America/Bogota")


def create_store(settings: Settings):
    if settings.drive_folder_id and (
        settings.oauth_client_file or settings.oauth_token_json or settings.oauth_token_file.exists()
    ):
        credentials = load_user_credentials(
            settings.oauth_client_file,
            settings.oauth_token_file,
            settings.oauth_token_json,
            authorize_interactively=not bool(settings.oauth_token_json),
        )
        return GoogleDriveStore(settings.drive_folder_id, credentials)
    if settings.require_drive:
        raise ValueError("Este proceso requiere Google Drive, pero no se configuró")
    LOGGER.warning("Google Drive no está configurado; se usará almacenamiento local en %s", settings.data_dir)
    return LocalStore(settings.data_dir)


def collect_trm(settings: Settings, store) -> int:
    observations = [TrmSource(settings.timeout_seconds).collect(datetime.now(BOGOTA).date())]
    return CsvRepository(store, "trm_diaria.csv", ("indicator", "effective_date")).upsert(observations)


def collect_actions(settings: Settings, store) -> int:
    observations = ActionsSource(settings.timeout_seconds).collect(datetime.now(BOGOTA).date())
    return CsvRepository(
        store, "acciones_semanales.csv", ("instrument_code", "reference_period")
    ).replace_partitions(observations, ("instrument_code",))


def collect_ipc(settings: Settings, store) -> int:
    observations = IpcSource(settings.timeout_seconds).collect()
    return CsvRepository(store, "inflacion_mensual.csv", ("measure", "reference_period")).upsert(
        observations
    )


def backfill_ipc(settings: Settings, store) -> int:
    observations = IpcSource(settings.timeout_seconds).collect_backfill(
        settings.data_dir / "anex-IPC-Variacion-nov2026.xlsx"
    )
    return CsvRepository(store, "inflacion_mensual.csv", ("measure", "reference_period")).upsert(
        observations
    )
