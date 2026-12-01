"""Synthetic vector stationery checks; never use customer certificate data."""

from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image
import pymupdf
import pytest

from app.main import create_app
from app.pdf import CertificateError
from app.starlab_backgrounds import LABEL, background_pdf, apply_background
from app.starlab_pdf import prepare_starlab_pdf
from test_starlab import configured_drive, issue_starlab
from test_portal import pdf_bytes


def test_background_is_native_vector_text_with_small_cached_output():
    data = background_pdf()
    assert background_pdf() is data and len(data) < 150_000
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        assert len(doc) == 1 and not doc[0].get_images()
        assert doc[0].get_text().count(LABEL) > 100
        for x, y, expected in [(2, 100, (3, 4, 41)), (2, 700, (0, 156, 102))]:
            pix = doc[0].get_pixmap(clip=pymupdf.Rect(x, y, x+1, y+1), alpha=False)
            assert max(abs(a-b) for a, b in zip(pix.pixel(0, 0), expected)) <= 2


def test_background_preserves_original_text_positions_and_readable_pdf():
    source = pdf_bytes(("STARLAB-SYNTHETIC-1", "STARLAB-SYNTHETIC-2"))
    result = prepare_starlab_pdf(source, "https://example.com/SIN-VALIDEZ", "no_acreditado")
    assert result.background_pages == (1, 2, 3)
    with pymupdf.open(stream=source, filetype="pdf") as old, pymupdf.open(stream=result.data, filetype="pdf") as new:
        for before, after in zip(old, list(new)[:2], strict=True):
            words = {tuple(word[:5]) for word in after.get_text("words")}
            assert all(tuple(word[:5]) in words for word in before.get_text("words"))
            assert before.rect == after.rect
            assert after.get_text().count(LABEL) > 100
        assert all(pymupdf.Rect(image["bbox"]).get_area() < page.rect.get_area() * .9
                   for page in new for image in page.get_image_info())


def test_only_starlab_background_metadata_and_destination(monkeypatch):
    drive = configured_drive(monkeypatch)
    with TestClient(create_app(certificate_storage=drive.storage())) as client:
        response = issue_starlab(client, fondo="no_acreditado")
        assert response.status_code == 201, response.text
        info = response.json()
        assert info["backgroundType"] == "no_acreditado" and info["backgroundMode"] == "vector"
        assert info["backgroundPages"] == [1, 2]
        assert info["appendedQrPage"] is True
        assert client.get(info["downloadUrl"]).status_code == 200


def test_landscape_and_flattened_source_are_rejected_before_saving():
    with pymupdf.open() as doc:
        doc.new_page(width=842, height=595)
        with pytest.raises(CertificateError, match="A4"):
            apply_background(doc)
    image = BytesIO()
    Image.new("RGB", (60, 84), "white").save(image, format="PNG")
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_image(page.rect, stream=image.getvalue())
        with pytest.raises(CertificateError, match="imagen"):
            apply_background(doc)
