from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

DRIVE_SCOPE = "https://www.googleapis.com/auth/drive"


def _save_token(path: Path, credentials: Credentials) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.chmod(0o700)
    fd, temporary = tempfile.mkstemp(prefix=".token-", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(credentials.to_json())
        os.replace(temporary, path)
        path.chmod(0o600)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def load_user_credentials(
    client_file: Path | None,
    token_file: Path,
    token_json: str | None = None,
    *,
    authorize_interactively: bool = True,
) -> Credentials:
    """Load/refresh institutional user OAuth credentials, prompting only on local runs."""
    credentials: Credentials | None = None
    if token_json:
        try:
            credentials = Credentials.from_authorized_user_info(
                json.loads(token_json), scopes=[DRIVE_SCOPE]
            )
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError("GOOGLE_OAUTH_TOKEN_JSON no contiene un token OAuth válido") from exc
    elif token_file.exists():
        try:
            credentials = Credentials.from_authorized_user_file(
                str(token_file), scopes=[DRIVE_SCOPE]
            )
        except (ValueError, OSError) as exc:
            raise ValueError(f"El token OAuth guardado en {token_file} no es válido") from exc

    if credentials and credentials.valid and credentials.has_scopes([DRIVE_SCOPE]):
        return credentials
    if credentials and credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        if not credentials.has_scopes([DRIVE_SCOPE]):
            raise ValueError("El token OAuth no tiene permiso de Google Drive requerido")
        if not token_json:
            _save_token(token_file, credentials)
        return credentials

    if not authorize_interactively:
        raise ValueError(
            "Falta GOOGLE_OAUTH_TOKEN_JSON válido para autenticar Drive en este entorno"
        )
    if client_file is None or not client_file.is_file():
        raise ValueError(
            "Primero configura GOOGLE_OAUTH_CLIENT_FILE con el JSON de cliente OAuth de tipo "
            "Aplicación de escritorio, o autoriza una sesión local para generar el token"
        )

    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(str(client_file), [DRIVE_SCOPE])
    credentials = flow.run_local_server(
        host="127.0.0.1", port=0, prompt="consent select_account", access_type="offline"
    )
    if not credentials.has_scopes([DRIVE_SCOPE]):
        raise ValueError("No se concedió el permiso requerido de Google Drive")
    _save_token(token_file, credentials)
    return credentials
