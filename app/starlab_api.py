"""Separate Starlab endpoints. Quality routes and conversion stay unchanged."""

import asyncio
from datetime import datetime, timezone
import hashlib
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import JSONResponse

from app.pdf import CertificateError
from app.processing import ProcessingBusy
from app.starlab_backgrounds import require_starlab_background, starlab_background_choices
from app.starlab_pdf import prepare_starlab_pdf
from app.starlab_storage import starlab_storage
from app.storage import DriveStorage, StorageError


class StarlabBodyGuard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") != "POST" or scope["path"] != "/api/starlab/documents":
            return await self.app(scope, receive, send)
        try:
            length = int(dict(scope["headers"]).get(b"content-length", b"0"))
        except ValueError:
            return await JSONResponse({"detail": "Tamaño de solicitud inválido."}, status_code=400)(scope, receive, send)
        limit = 18 * 1024 * 1024
        if length > limit:
            return await JSONResponse({"detail": "La carga supera el límite permitido."}, status_code=413)(scope, receive, send)
        received = 0

        async def bounded_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise StarletteHTTPException(413, "La carga supera el límite permitido.")
            return message

        await self.app(scope, bounded_receive, send)


def register_starlab(app, account, origin, read_upload):
    store = starlab_storage(account)
    app.state.starlab_storage = store
    app.add_middleware(StarlabBodyGuard)

    @app.get("/api/starlab/config")
    async def configuration():
        backgrounds = starlab_background_choices()
        return {"company": "starlab", "label": "Starlab Perú S.A.C.",
                "ready": store.ready, "backend": store.backend,
                "inputFormats": ["pdf", "xlsx", "xlsm"], "excelEnabled": True,
                "officialBackgroundsAvailable": any(option["available"] for option in backgrounds),
                "backgroundOptions": backgrounds,
                "qrPlacement": "header"}

    async def info_for(identifier):
        info = await asyncio.to_thread(store.metadata, str(identifier))
        if info.get("company") != "starlab":
            raise StorageError("Documento de Starlab no encontrado.", 404)
        return info

    @app.get("/api/starlab/documents/{identifier}")
    async def details(identifier: UUID):
        return await info_for(identifier)

    @app.get("/api/starlab/documents/{identifier}/download")
    async def download(identifier: UUID):
        info = await info_for(identifier)
        if store.backend == "local":
            return FileResponse(store.local_pdf(str(identifier)), media_type="application/pdf",
                                filename=info["filename"])
        data = await asyncio.to_thread(store.download, info)
        return Response(data, media_type="application/pdf",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(info['filename'])}"})

    @app.post("/api/starlab/documents", status_code=201)
    async def issue(pdf: UploadFile | None = File(None), excel: UploadFile | None = File(None),
                    fondo: str = Form("preserve")):
        try:
            background = require_starlab_background(fondo)
        except CertificateError as error:
            raise HTTPException(422, str(error)) from error
        if not store.ready:
            raise StorageError("La carpeta de emisión de Starlab todavía no está configurada. Quality conserva su configuración.")
        if (pdf is None) == (excel is None):
            raise HTTPException(422, "Selecciona un solo archivo PDF, XLSX o XLSM.")
        upload = pdf if pdf is not None else excel
        source_type = "pdf" if pdf is not None else "xlsx"
        name = (upload.filename or "").replace("\\", "/").split("/")[-1]
        name = "".join(char for char in name if ord(char) >= 32 and ord(char) != 127).strip()
        extensions = (".pdf",) if pdf is not None else (".xlsx", ".xlsm")
        if not name.lower().endswith(extensions):
            raise HTTPException(422, "Carga un PDF en el campo PDF, o un archivo Excel .xlsx o .xlsm en el campo Excel.")
        filename = (name.rsplit(".", 1)[0][:176] or "documento") + ".pdf"
        data = await read_upload(upload, 15 * 1024 * 1024)
        if pdf is not None and not data.startswith(b"%PDF-"):
            raise HTTPException(422, "El archivo debe ser un PDF válido.")
        if excel is not None and not data.startswith(b"PK\x03\x04"):
            raise HTTPException(422, "El archivo debe ser un Excel .xlsx o .xlsm válido y sin contraseña.")
        identifier = str(uuid4())

        async def emit():
            await asyncio.to_thread(store.start)
            publication = await asyncio.to_thread(store.allocate, identifier, origin)
            try:
                result = await asyncio.get_running_loop().run_in_executor(
                    app.state.executor, prepare_starlab_pdf, data, publication.verification_url, source_type, background)
            except CertificateError as error:
                raise HTTPException(422, str(error)) from error
            info = {"id": identifier, "company": "starlab", "filename": filename, "sourceType": source_type,
                    "createdAt": datetime.now(timezone.utc).isoformat(),
                    "verificationUrl": publication.verification_url,
                    "downloadUrl": f"/api/starlab/documents/{identifier}/download",
                    "sha256": hashlib.sha256(result.data).hexdigest(),
                    "originalPages": result.original_pages, "stampPages": list(result.qr_pages),
                    "backgroundPages": list(range(1, result.original_pages + 1)) if background != "preserve" else [],
                    "warnings": list(result.warnings)}
            await asyncio.to_thread(store.save, identifier, result.data, info, publication)
            return info

        async def queued():
            if isinstance(store, DriveStorage):
                async with app.state.drive_emission:
                    return await emit()
            return await emit()

        try:
            return await app.state.processing.run(queued)
        except ProcessingBusy:
            raise HTTPException(429, "Ya hay tres archivos en preparación. Espera a que termine uno.",
                                headers={"Retry-After": "5"}) from None
