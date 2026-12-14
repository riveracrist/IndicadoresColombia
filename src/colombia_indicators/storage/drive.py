from __future__ import annotations

import io
import logging

from google.oauth2.credentials import Credentials

LOGGER = logging.getLogger(__name__)


class GoogleDriveStore:
    def __init__(self, folder_id: str, credentials: Credentials):
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaIoBaseDownload, MediaIoBaseUpload

        self.service = build("drive", "v3", credentials=credentials, cache_discovery=False)
        self.folder_id = folder_id
        self._download_class = MediaIoBaseDownload
        self._upload_class = MediaIoBaseUpload

    def verify_folder(self) -> str:
        folder = self.service.files().get(
            fileId=self.folder_id,
            fields="id,name,mimeType,trashed,capabilities(canAddChildren)",
            supportsAllDrives=True,
        ).execute()
        if folder.get("mimeType") != "application/vnd.google-apps.folder" or folder.get("trashed"):
            raise ValueError("GOOGLE_DRIVE_FOLDER_ID no corresponde a una carpeta activa")
        if not folder.get("capabilities", {}).get("canAddChildren"):
            raise PermissionError("La cuenta OAuth puede ver la carpeta, pero no crear archivos en ella")
        return folder["name"]

    def _find(self, name: str) -> dict | None:
        escaped = name.replace("'", "\\'")
        response = (
            self.service.files()
            .list(
                q=f"'{self.folder_id}' in parents and name = '{escaped}' and trashed = false",
                spaces="drive",
                fields="files(id,name,mimeType)",
                pageSize=100,
                includeItemsFromAllDrives=True,
                supportsAllDrives=True,
            )
            .execute()
        )
        files = response.get("files", [])
        if len(files) > 1:
            raise RuntimeError(f"Hay archivos duplicados llamados {name!r} en Drive")
        return files[0] if files else None

    def read(self, name: str) -> bytes | None:
        file_info = self._find(name)
        if not file_info:
            return None
        request = self.service.files().get_media(
            fileId=file_info["id"], supportsAllDrives=True
        )
        buffer = io.BytesIO()
        downloader = self._download_class(buffer, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        return buffer.getvalue()

    def write(self, name: str, content: bytes, mime_type: str = "text/csv") -> None:
        media = self._upload_class(io.BytesIO(content), mimetype=mime_type, resumable=True)
        existing = self._find(name)
        if existing:
            (
                self.service.files()
                .update(
                    fileId=existing["id"],
                    media_body=media,
                    supportsAllDrives=True,
                )
                .execute()
            )
            LOGGER.info("Actualizado archivo Drive %s", name)
            return
        (
            self.service.files()
            .create(
                body={"name": name, "parents": [self.folder_id]},
                media_body=media,
                fields="id,name",
                supportsAllDrives=True,
            )
            .execute()
        )
        LOGGER.info("Creado archivo Drive %s", name)
