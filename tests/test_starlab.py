"""Synthetic dual-company checks; no customer file or production folder is uploaded."""

from copy import deepcopy
from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image
import pymupdf
import pytest
import zxingcpp

from app.main import create_app
from app.pdf import CertificateError
from app.starlab_pdf import prepare_starlab_pdf
from app.starlab_storage import StarlabDriveStorage
from test_drive import FakeDrive, ROOT
from test_portal import pdf_bytes, upload


STARLAB_ROOT = "folder_for_starlab_tests_only"


def configured_drive(monkeypatch):
    monkeypatch.setenv("STARLAB_GOOGLE_DRIVE_FOLDER_ID", STARLAB_ROOT)
    drive = FakeDrive()
    drive.files[STARLAB_ROOT] = {
        "id": STARLAB_ROOT, "name": "Synthetic Starlab folder",
        "mimeType": "application/vnd.google-apps.folder", "parents": [ROOT],
        "capabilities": {"canAddChildren": True},
    }
    return drive


def issue_starlab(client, source=None, filename="same-name.pdf", **fields):
    return client.post("/api/starlab/documents",
                       files={"pdf": (filename, source or pdf_bytes(), "application/pdf")},
                       data=fields)


def test_starlab_preserves_every_original_page_and_adds_a_readable_qr():
    source = pdf_bytes(("STL-SYNTHETIC-01", "EVALUACION-SIN-VALIDEZ"))
    url = "https://drive.google.com/file/d/SYNTHETIC_STARLAB_SIN_VALIDEZ/view"
    result = prepare_starlab_pdf(source, url)
    assert result.original_pages == 2 and result.qr_page == 3
    with pymupdf.open(stream=source, filetype="pdf") as before, \
            pymupdf.open(stream=result.data, filetype="pdf") as after:
        assert len(after) == len(before) + 1
        for old, new in zip(before, list(after)[:len(before)], strict=True):
            assert old.rect == new.rect and old.rotation == new.rotation
            assert old.get_text("words") == new.get_text("words")
            assert old.get_pixmap().samples == new.get_pixmap().samples
        qr = after[-1]
        link = next(link for link in qr.get_links() if link.get("uri") == url)
        image = Image.open(BytesIO(qr.get_pixmap(matrix=pymupdf.Matrix(3, 3), clip=link["from"]).tobytes("png")))
        assert zxingcpp.read_barcode(image).text == url
        assert "STARLAB" in qr.get_text()


def test_quality_and_starlab_with_same_filename_use_different_folders_and_qrs(monkeypatch):
    drive = configured_drive(monkeypatch)
    account = drive.storage()
    app = create_app(certificate_storage=account, public_url="https://example.com")
    assert app.state.starlab_storage.client is account.client
    assert app.state.starlab_storage.write_lock is account.write_lock
    with TestClient(app) as client:
        quality = upload(client)
        assert quality.status_code == 201, quality.text
        qinfo = quality.json()
        before = deepcopy(drive.files[qinfo["driveFileId"]])
        starlab = issue_starlab(client, filename=qinfo["filename"])
        assert starlab.status_code == 201, starlab.text
        sinfo = starlab.json()
        assert sinfo["company"] == "starlab"
        assert qinfo["id"] != sinfo["id"]
        assert qinfo["verificationUrl"] != sinfo["verificationUrl"]
        assert qinfo["filename"] == sinfo["filename"]
        assert drive.files[qinfo["driveFileId"]] == before
        assert drive.files[qinfo["driveFileId"]]["parents"] == [ROOT]
        assert drive.files[sinfo["driveFileId"]]["parents"] == [STARLAB_ROOT]
        assert client.get(sinfo["downloadUrl"]).status_code == 200
        assert client.get(qinfo["downloadUrl"]).status_code == 200
        assert client.get("/api/starlab/documents/" + qinfo["id"]).status_code == 404
        assert client.get("/api/starlab/documents/" + qinfo["id"] + "/download").status_code == 404
        assert client.get("/api/starlab/documents/" + sinfo["id"]).json()["company"] == "starlab"
    assert drive.token_requests == 1
    assert account.folder_id == ROOT


@pytest.mark.parametrize("folder", ["", ROOT, "bad"])
def test_missing_invalid_or_quality_folder_cannot_be_used_for_starlab(monkeypatch, folder):
    monkeypatch.setenv("STARLAB_GOOGLE_DRIVE_FOLDER_ID", folder)
    drive = FakeDrive()
    with TestClient(create_app(certificate_storage=drive.storage())) as client:
        config = client.get("/api/starlab/config")
        assert config.status_code == 200 and not config.json()["ready"]
        assert "folder" not in config.json()
        assert issue_starlab(client).status_code == 503
        assert drive.token_requests == 0 and drive.writes == []
        assert upload(client).status_code == 201


def test_starlab_local_storage_is_separate_and_quality_stays_unchanged(tmp_path):
    with TestClient(create_app(tmp_path / "quality", "https://example.com")) as client:
        assert not (tmp_path / "quality" / "starlab").exists()
        quality = upload(client).json()
        starlab = issue_starlab(client)
        assert starlab.status_code == 201, starlab.text
        info = starlab.json()
        assert (tmp_path / "quality" / quality["id"] / "certificate.pdf").is_file()
        assert (tmp_path / "quality" / "starlab" / info["id"] / "certificate.pdf").is_file()
        assert client.get(info["downloadUrl"]).status_code == 200
        assert "/api/starlab/documents/" in info["verificationUrl"]
        assert client.get(quality["downloadUrl"]).status_code == 200


@pytest.mark.parametrize("background", ["accredited", "acreditado", "no_acreditado"])
def test_starlab_cannot_fall_back_to_quality_backgrounds(monkeypatch, background):
    drive = configured_drive(monkeypatch)
    with TestClient(create_app(certificate_storage=drive.storage())) as client:
        config = client.get("/api/starlab/config").json()
        assert {option["value"]: option["available"] for option in config["backgroundOptions"]} == {
            "accredited": False, "non-accredited": True}
        assert issue_starlab(client, fondo=background).status_code == 422
    assert drive.token_requests == 0 and drive.writes == []


def test_starlab_rejects_invalid_excel_before_using_drive(monkeypatch):
    drive = configured_drive(monkeypatch)
    with TestClient(create_app(certificate_storage=drive.storage())) as client:
        assert client.get("/api/starlab/config").json()["inputFormats"] == ["pdf", "xlsx", "xlsm"]
        response = client.post("/api/starlab/documents", files={"excel": ("synthetic.xlsx", b"not an excel")})
        assert response.status_code == 422 and "Excel" in response.json()["detail"]
    assert drive.token_requests == 0 and drive.writes == []


def test_failed_starlab_sharing_leaves_existing_quality_files_unchanged(monkeypatch):
    drive = configured_drive(monkeypatch)
    with TestClient(create_app(certificate_storage=drive.storage())) as client:
        qinfo = upload(client).json()
        previous = deepcopy(drive.files)
        drive.fail_permission = True
        response = issue_starlab(client)
        assert response.status_code == 503
        assert drive.files == previous
        assert client.get(qinfo["downloadUrl"]).status_code == 200


def test_starlab_upload_size_guard_does_not_touch_quality():
    with TestClient(create_app()) as client:
        response = client.post("/api/starlab/documents", content=b"x",
                               headers={"Content-Length": str(19 * 1024 * 1024)})
        assert response.status_code == 413
        assert client.get("/healthz").status_code == 200


def test_starlab_rejects_invalid_or_locked_pdf():
    with pytest.raises(CertificateError):
        prepare_starlab_pdf(b"not a PDF", "https://example.com")
    with pymupdf.open(stream=pdf_bytes(), filetype="pdf") as doc:
        locked = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,
                            user_pw="locked-test", owner_pw="owner-test")
    with pytest.raises(CertificateError, match="contraseña"):
        prepare_starlab_pdf(locked, "https://example.com")


def test_starlab_does_not_own_or_close_the_shared_drive_client(monkeypatch):
    drive = configured_drive(monkeypatch)
    account = drive.storage()
    view = StarlabDriveStorage(account, STARLAB_ROOT)
    view.close()
    assert not account.client.is_closed
    account.close()
