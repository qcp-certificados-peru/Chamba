"""Read-only check of the configured Drive destination and an optional issued PDF."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.drive_records import decode_record, original_file
from app.starlab_storage import starlab_storage
from app.storage import DriveStorage, FILE_ID, StorageError, storage_from_environment


def check_file(storage, file_id, company):
    pdf = storage._json(storage._request("GET", f"/files/{file_id}", params={
        "fields": "id,mimeType,trashed,parents,appProperties", "supportsAllDrives": "true",
    }))
    if pdf.get("id") != file_id or pdf.get("mimeType") != "application/pdf" or pdf.get("trashed"):
        raise StorageError("El archivo indicado debe ser un PDF activo de Google Drive.")
    properties = pdf.get("appProperties", {})
    if not original_file(properties, file_id):
        raise StorageError("El archivo indicado no corresponde a una emisión original del portal.")
    try:
        record = decode_record(properties)
    except ValueError as error:
        raise StorageError(str(error)) from None
    if record.get("driveFileId") != file_id or record.get("company", "quality") != company:
        raise StorageError("El PDF corresponde a otra emisión o empresa.")
    if pdf.get("parents") != [storage.folder_id]:
        raise StorageError("El PDF emitido está fuera de la carpeta configurada para esta empresa.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--company", choices=("quality", "starlab"), default="quality")
    parser.add_argument("--file-id", help="ID del PDF emitido, después de /file/d/ en su enlace de Drive")
    args = parser.parse_args(argv)
    if args.file_id is not None and not FILE_ID.fullmatch(args.file_id):
        parser.error("--file-id requiere solo el identificador del PDF de Drive.")
    account = storage_from_environment(Path("data/certificates"), 1024 * 1024 * 1024)
    try:
        if not isinstance(account, DriveStorage):
            raise SystemExit("Selecciona CERTIFICATE_STORAGE_BACKEND=drive para comprobar la conexión.")
        if not account.ready:
            raise SystemExit("Faltan las variables de Google Drive. Configúralas sin compartir secretos en el chat.")
        storage = starlab_storage(account) if args.company == "starlab" else account
        if not storage.ready:
            raise SystemExit("STARLAB_GOOGLE_DRIVE_FOLDER_ID debe identificar una carpeta distinta a la de Quality.")
        storage._root()
        if args.file_id is not None:
            check_file(storage, args.file_id, args.company)
        print("Conexión autorizada: carpeta accesible, restringida y con permiso para guardar archivos.")
        if args.file_id is not None:
            print("El PDF original emitido está en la carpeta configurada para la empresa seleccionada.")
        print("Comprobación de solo lectura; no se creó ni publicó ningún certificado.")
    except StorageError as error:
        raise SystemExit(str(error)) from None
    finally:
        account.close()


if __name__ == "__main__":
    main()
