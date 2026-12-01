import pytest

from app.drive_records import encode_record
from scripts import check_drive
from test_drive import ROOT
from test_starlab import STARLAB_ROOT, configured_drive


@pytest.mark.parametrize("company, current_folder, message", [
    ("starlab", STARLAB_ROOT, None),
    ("starlab", ROOT, "fuera de la carpeta configurada"),
    ("quality", STARLAB_ROOT, "otra emisión o empresa"),
])
def test_check_drive_verifies_original_pdf_and_current_folder_without_writes(
    monkeypatch, capsys, company, current_folder, message
):
    drive = configured_drive(monkeypatch)
    monkeypatch.setattr(check_drive, "storage_from_environment", lambda *_: drive.storage())
    file_id = drive.new_id()
    drive.files[file_id] = {
        "id": file_id,
        "mimeType": "application/pdf",
        "parents": [current_folder],
        "content": b"synthetic",
        "appProperties": encode_record({
            "id": "12345678-1234-1234-1234-123456789abc",
            "driveFileId": file_id,
            "company": "starlab",
        }),
    }
    args = ["--company", company, "--file-id", file_id]
    if message:
        with pytest.raises(SystemExit, match=message):
            check_drive.main(args)
    else:
        check_drive.main(args)
        assert "El PDF original emitido está en la carpeta" in capsys.readouterr().out
    assert drive.writes == []
