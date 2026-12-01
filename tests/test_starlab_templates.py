from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import Workbook
from PIL import Image
import pymupdf
import pytest
import qrcode
import zxingcpp

from app.main import create_app
from app.pdf import CertificateError
from app.starlab_pdf import prepare_starlab_pdf
from test_starlab import STARLAB_ROOT, configured_drive


HEADER_QR = pymupdf.Rect(73, 74, 121, 122)
EXTRA_QR = pymupdf.Rect(420, 410, 468, 458)
OLD_URL = "https://example.com/old-starlab"
NEW_URL = "https://example.com/new-starlab"


def qr_png(value):
    output = BytesIO()
    qrcode.make(value).save(output, format="PNG")
    return output.getvalue()


def read_qr(page, area):
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(3, 3), clip=area)
    with Image.open(BytesIO(pixmap.tobytes("png"))) as image:
        return zxingcpp.read_barcode(image).text


def template_pdf(*, reused_qr=False):
    with pymupdf.open() as doc:
        for number in range(1, 4):
            page = doc.new_page(width=612, height=792)
            page.insert_text((127, 89), "Escanee este QR", fontsize=9)
            page.insert_text((127, 101), "Para consultar el documento", fontsize=8)
            page.insert_text((80, 270), "CERTIFICADO FICTICIO SIN VALIDEZ")
            page.insert_text((80, 740), f"Pagina {number} de 3")
            page.insert_image(HEADER_QR, stream=qr_png(OLD_URL))
            page.insert_link({"kind": pymupdf.LINK_URI, "from": HEADER_QR, "uri": OLD_URL})
            extra = OLD_URL if reused_qr else "QR de inventario"
            page.insert_image(EXTRA_QR, stream=qr_png(extra))
        return doc.tobytes(garbage=4)


def test_starlab_replaces_header_codes_and_preserves_unrelated_codes():
    source = template_pdf()
    result = prepare_starlab_pdf(source, NEW_URL)
    assert result.original_pages == 3
    assert result.qr_pages == (1, 2, 3)
    with pymupdf.open(stream=source) as original, pymupdf.open(stream=result.data) as final:
        for before, after in zip(original, final, strict=True):
            assert before.rect == after.rect
            assert before.get_text("words") == after.get_text("words")
            assert read_qr(after, HEADER_QR) == NEW_URL
            assert read_qr(after, EXTRA_QR) == "QR de inventario"
            assert [link.get("uri") for link in after.get_links()] == [NEW_URL]


def test_starlab_rejects_a_header_qr_reused_elsewhere():
    with pytest.raises(CertificateError, match="fuera del espacio"):
        prepare_starlab_pdf(template_pdf(reused_qr=True), NEW_URL)


def test_starlab_excel_uses_own_destination_and_keeps_qr_in_header(monkeypatch):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Certificado"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_LETTER
    sheet.print_area = "A1:H20"
    sheet["D3"] = "Escanee este QR"
    sheet["D4"] = "Para consultar el documento"
    sheet["A10"] = "FICTICIO SIN VALIDEZ"
    output = BytesIO()
    workbook.save(output)
    drive = configured_drive(monkeypatch)

    with TestClient(create_app(certificate_storage=drive.storage())) as client:
        response = client.post(
            "/api/starlab/documents",
            files={"excel": ("starlab-ficticio.xlsx", output.getvalue())},
            data={"fondo": "non-accredited"},
        )
        assert response.status_code == 201, response.text
        result = response.json()
        assert result["sourceType"] == "xlsx"
        assert result["filename"] == "starlab-ficticio.pdf"
        assert result["stampPages"] == result["backgroundPages"] == [1]
        assert drive.files[result["driveFileId"]]["parents"] == [STARLAB_ROOT]
        download = client.get(result["downloadUrl"])
        assert download.status_code == 200

    with pymupdf.open(stream=download.content) as doc:
        assert len(doc) == 1
        page = doc[0]
        assert "FICTICIO SIN VALIDEZ" in page.get_text()
        [link] = page.get_links()
        [guide] = page.search_for("Escanee este QR")
        assert link["from"].x1 < guide.x0
        assert read_qr(page, link["from"]) == result["verificationUrl"] == result["driveUrl"]
