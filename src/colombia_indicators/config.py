from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    report_dir: Path
    drive_folder_id: str | None
    oauth_client_file: Path | None
    oauth_token_file: Path
    oauth_token_json: str | None
    require_drive: bool
    timeout_seconds: int

    @classmethod
    def from_env(cls) -> "Settings":
        folder_id = os.getenv("GOOGLE_DRIVE_FOLDER_ID", "").strip()
        client_file = os.getenv("GOOGLE_OAUTH_CLIENT_FILE", "").strip()
        token_json = os.getenv("GOOGLE_OAUTH_TOKEN_JSON", "").strip() or None
        token_file_value = os.getenv("GOOGLE_OAUTH_TOKEN_FILE", "").strip()
        token_file = Path(token_file_value or (
            Path.home() / ".config" / "indicadores-co" / "token.json"
        )).expanduser()
        require_drive = os.getenv("REQUIRE_GOOGLE_DRIVE", "false").lower() == "true"
        has_oauth = bool(client_file or token_json or token_file.exists())
        if bool(folder_id) != has_oauth:
            raise ValueError(
                "GOOGLE_DRIVE_FOLDER_ID y las credenciales OAuth de usuario deben configurarse juntos"
            )
        if require_drive and (not folder_id or not has_oauth):
            raise ValueError(
                "Drive es obligatorio; configura GOOGLE_DRIVE_FOLDER_ID y OAuth de usuario "
                "(GOOGLE_OAUTH_CLIENT_FILE o GOOGLE_OAUTH_TOKEN_JSON)"
            )
        try:
            timeout = int(os.getenv("HTTP_TIMEOUT_SECONDS", "30"))
        except ValueError as exc:
            raise ValueError("HTTP_TIMEOUT_SECONDS debe ser entero") from exc
        if timeout < 1:
            raise ValueError("HTTP_TIMEOUT_SECONDS debe ser positivo")
        return cls(
            data_dir=Path(os.getenv("DATA_DIR", "data")),
            report_dir=Path(os.getenv("REPORT_DIR", "reports")),
            drive_folder_id=folder_id or None,
            oauth_client_file=Path(client_file).expanduser() if client_file else None,
            oauth_token_file=token_file,
            oauth_token_json=token_json,
            require_drive=require_drive,
            timeout_seconds=timeout,
        )


def configure_logging() -> None:
    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
