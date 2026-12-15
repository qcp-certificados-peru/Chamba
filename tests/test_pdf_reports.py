"""Synthetic reports: direct background downloads must never publish to storage."""

from urllib.parse import unquote

from fastapi.testclient import TestClient
import pymupdf
import pytest

from app.backgrounds import REPORT_BACKGROUND, load_letterhead, verify_letterhead
from app.documents import prepare_document
from app.main import create_app
from app.pdf_reports import classify_pdf, is_technical_report
from test_backgrounds import synthetic_backgrounds
from test_drive import FakeDrive, ROOT
from test_pdf_certificate import certificate_pdf


def report_pdf(title="INFORME TÉCNICO DE MANTENIMIENTO Y CALIFICACIÓN", **options):
    with pymupdf.open(stream=certificate_pdf(guide=False, **options), filetype="pdf") as doc:
        doc[0].insert_text((80, 105), title, fontsize=9)
        return doc.tobytes()


@pytest.mark.parametrize("title", [
    "INFORME TÉCNICO",
    "Informe técnico N° 047-2026",
    "INFORME TÉCNICO DE VERIFICACIÓN",
    "INFORME TÉCNICO DE MANTENIMIENTO Y CALIFICACIÓN",
    "Informe tecnico de mantenimiento preventivo",
    "INFORME TÉCNICO DE CALIFICACIÓN",
    "INFORME DE CALIFICACION",
    "INFORME TECNICO MANTENIMIENTO Y CALIBRACION",
    "INFORME TÉCNICO - MANTENIMIENTO Y CALIBRACIÓN",
    "Informe técnico: calibración",
    "INFORME DE CALIBRACION",
    "INFORME\nTÉCNICO DE\nCALIFICACIÓN",
])
def test_recognizes_report_headings(title):
    assert is_technical_report(report_pdf(title))


@pytest.mark.parametrize("placement", ["paragraph", "bottom", "second_page", "certificate_heading"])
def test_mentions_do_not_turn_certificates_into_reports(placement):
    with pymupdf.open(stream=certificate_pdf(), filetype="pdf") as doc:
        page = doc[1] if placement == "second_page" else doc[0]
        point = (80, 600) if placement == "bottom" else (80, 280)
        text = "INFORME TÉCNICO DE MANTENIMIENTO"
        if placement == "paragraph":
            text = "Referencia al informe técnico de mantenimiento anterior."
        if placement in {"certificate_heading", "bottom"}:
            page.insert_text((80, 100), "CERTIFICADO DE CALIBRACION")
        page.insert_text(point, text, fontsize=9)
        assert not is_technical_report(doc.tobytes())


@pytest.mark.parametrize("kind", ["acreditado", "no_acreditado", REPORT_BACKGROUND])
@pytest.mark.parametrize("existing_qr", [False, True])
def test_background_only_preserves_pages_words_tables_images_and_existing_links(
        synthetic_backgrounds, kind, existing_qr):
    source = report_pdf(existing_qr=existing_qr)
    url = "https://example.com/must-not-be-inserted"
    result = prepare_document(source, "pdf", "QCP-2026-9999", url,
                              b"not-a-signature", certificate_type="" if kind == REPORT_BACKGROUND else kind,
                              pdf_mode="auto" if kind == REPORT_BACKGROUND else "background",
                              format_code="F-GCA-10.99", format_version="99")
    assert result.stamp_pages == [] and not result.signature_included
    assert result.replacements == 0 and result.warnings == []
    assert result.background_pages == [1, 2]
    selected = load_letterhead(kind)
    with pymupdf.open(stream=source, filetype="pdf") as before, \
            pymupdf.open(stream=result.data, filetype="pdf") as after:
        assert len(before) == len(after) == 2
        assert verify_letterhead(after, selected, preserve_page_size=True) == [1, 2]
        for old, new in zip(before, after, strict=True):
            assert old.rect == new.rect and old.rotation == new.rotation
            assert old.get_text("words") == new.get_text("words")
            shapes = lambda page: [{k: v for k, v in drawing.items() if k != "seqno"}
                                   for drawing in page.get_drawings()]
            assert shapes(old) == shapes(new)
            links = lambda page: [{k: v for k, v in link.items() if k not in {"xref", "id"}}
                                  for link in page.get_links()]
            assert links(old) == links(new)
            original_images = [(i["width"], i["height"], i["bbox"], i["digest"])
                               for i in old.get_image_info(hashes=True)]
            preserved_images = [(i["width"], i["height"], i["bbox"], i["digest"])
                                for i in new.get_image_info(hashes=True)
                                if i["digest"] != selected.digest]
            assert original_images == preserved_images
            assert not any(link.get("uri") == url for link in new.get_links())


@pytest.mark.parametrize("kind", ["acreditado", "no_acreditado"])
def test_automatic_report_uses_report_background_even_with_old_certificate_selection(kind):
    drive = FakeDrive()
    source = report_pdf()
    with TestClient(create_app(certificate_storage=drive.storage())) as client:
        response = client.post("/api/certificates", files={
            "pdf": ("Informe técnico.pdf", source, "application/pdf"),
            "firma": ("invalid.png", b"invalid", "image/png"),
        }, data={"tipoCertificado": kind, "codigoCorrecto": "not-a-code"})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/pdf")
    assert response.headers["x-processing-mode"] == "background-only"
    assert "Informe técnico.pdf" in unquote(response.headers["content-disposition"])
    assert drive.token_requests == 0
    assert drive.writes == [] and set(drive.files) == {ROOT}
    with pymupdf.open(stream=response.content, filetype="pdf") as doc:
        assert len(doc) == 2
        assert verify_letterhead(doc, load_letterhead(REPORT_BACKGROUND), preserve_page_size=True) == [1, 2]


def test_report_download_does_not_store_local_files_or_depend_on_quota(
        tmp_path, monkeypatch, synthetic_backgrounds):
    monkeypatch.setenv("MAX_STORAGE_MB", "0")
    with TestClient(create_app(tmp_path / "store")) as client:
        response = client.post("/api/certificates", files={"pdf": ("report.pdf", report_pdf())})
    assert response.status_code == 200
    assert not list((tmp_path / "store").rglob("*.pdf"))
    assert not list((tmp_path / "store").rglob("*.json"))


@pytest.mark.parametrize("kind", [REPORT_BACKGROUND, "unknown"])
def test_report_requires_a_valid_background_without_using_drive(kind):
    drive = FakeDrive()
    with TestClient(create_app(certificate_storage=drive.storage())) as client:
        response = client.post("/api/certificates", files={"pdf": ("report.pdf", report_pdf())},
                               data={"tipoCertificado": kind})
    assert response.status_code == 422
    assert drive.token_requests == 0 and drive.writes == []


def test_report_preserves_existing_permissions_instead_of_applying_certificate_password(
        monkeypatch, synthetic_backgrounds):
    monkeypatch.setenv("CERTIFICATE_PDF_OWNER_PASSWORD", "certificate-owner-test")
    plain = prepare_document(report_pdf(), "pdf", "", "", certificate_type="no_acreditado")
    with pymupdf.open(stream=plain.data, filetype="pdf") as doc:
        assert not doc.metadata["encryption"]
    with pymupdf.open(stream=report_pdf(), filetype="pdf") as doc:
        protected = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,
                               owner_pw="original-owner-test", user_pw="",
                               permissions=pymupdf.PDF_PERM_PRINT)
    result = prepare_document(protected, "pdf", "", "", certificate_type="acreditado")
    with pymupdf.open(stream=result.data, filetype="pdf") as doc:
        assert not doc.needs_pass and not doc.permissions & pymupdf.PDF_PERM_COPY
        assert doc.authenticate("certificate-owner-test") == 0
        assert doc.authenticate("original-owner-test") == 4


def test_signed_report_is_rejected_without_creating_a_drive_file(synthetic_backgrounds):
    with pymupdf.open(stream=report_pdf(), filetype="pdf") as doc:
        widget = pymupdf.Widget()
        widget.field_type = pymupdf.PDF_WIDGET_TYPE_SIGNATURE
        widget.field_name = "signed"
        widget.rect = pymupdf.Rect(100, 400, 200, 450)
        doc[0].add_widget(widget)
        source = doc.tobytes()
    drive = FakeDrive()
    with TestClient(create_app(certificate_storage=drive.storage())) as client:
        response = client.post("/api/certificates", files={"pdf": ("report.pdf", source)},
                               data={"tipoCertificado": "acreditado"})
    assert response.status_code == 422 and "firma digital" in response.json()["detail"]
    assert drive.token_requests == 0 and drive.writes == []


def test_invalid_and_password_locked_pdf_do_not_crash_detection():
    assert not is_technical_report(b"not a PDF")
    assert not is_technical_report(b"%PDF-corrupt")
    with pymupdf.open(stream=report_pdf(), filetype="pdf") as doc:
        encrypted = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,
                               owner_pw="owner-test", user_pw="locked-test")
    assert not is_technical_report(encrypted)


def test_report_heading_below_the_middle_of_page_is_detected():
    with pymupdf.open(stream=report_pdf("RESULTADOS"), filetype="pdf") as doc:
        doc[0].insert_text((80, 580), "INFORME TECNICO MANTENIMIENTO", fontsize=11)
        assert is_technical_report(doc.tobytes())


@pytest.mark.parametrize("kind", ["acreditado", "no_acreditado"])
@pytest.mark.parametrize("title", ["DOCUMENTO SIN TITULO", "INFORME TECNICO DE MATNEMIENTO",
                                  "INFORME TECNICO N. 001"])
def test_explicit_background_mode_needs_no_title_or_qr_and_never_uses_drive(kind, title):
    source = report_pdf(title)
    drive = FakeDrive()
    with TestClient(create_app(certificate_storage=drive.storage())) as client:
        response = client.post("/api/certificates", files={"pdf": ("documento.pdf", source)},
                               data={"tipoCertificado": kind, "modoPdf": "background"})
    assert response.status_code == 200, response.text
    assert response.headers["x-processing-mode"] == "background-only"
    assert drive.token_requests == 0 and drive.writes == [] and set(drive.files) == {ROOT}
    with pymupdf.open(stream=source, filetype="pdf") as before, \
            pymupdf.open(stream=response.content, filetype="pdf") as after:
        assert len(before) == len(after) == 2
        assert verify_letterhead(after, load_letterhead(kind), preserve_page_size=True) == [1, 2]
        for old, new in zip(before, after, strict=True):
            assert old.get_text("words") == new.get_text("words")
            assert old.rect == new.rect
            assert not new.get_links() or all(link.get("uri") == "https://example.com/keep-link"
                                             for link in new.get_links())


def test_explicit_certificate_mode_keeps_qr_and_drive_for_report_like_titles():
    with pymupdf.open(stream=certificate_pdf(), filetype="pdf") as doc:
        doc[0].insert_text((80, 105), "INFORME TECNICO MANTENIMIENTO", fontsize=9)
        source = doc.tobytes()
    assert classify_pdf(source) == "review"
    drive = FakeDrive()
    with TestClient(create_app(certificate_storage=drive.storage())) as client:
        response = client.post("/api/certificates", files={"pdf": ("certificate.pdf", source)},
                               data={"tipoCertificado": "acreditado", "modoPdf": "certificate"})
        assert response.status_code == 201, response.text
        info = response.json()
        pdf = client.get(info["downloadUrl"]).content
    assert info["stampPages"] == [1] and info["driveUrl"]
    assert set(drive.files) == {ROOT, info["driveFileId"]}
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        assert any(link.get("uri") == info["verificationUrl"] for link in doc[0].get_links())


@pytest.mark.parametrize("kind", ["", "unknown"])
def test_manual_background_validates_background_without_drive(kind):
    drive = FakeDrive()
    with TestClient(create_app(certificate_storage=drive.storage())) as client:
        response = client.post("/api/certificates", files={"pdf": ("document.pdf", report_pdf("OTHER"))},
                               data={"tipoCertificado": kind, "modoPdf": "background"})
    assert response.status_code == 422
    assert drive.token_requests == 0 and drive.writes == []


@pytest.mark.parametrize("source_type,mode", [("pdf", "invalid"), ("excel", "background"),
                                            ("excel", "certificate")])
def test_invalid_or_excel_pdf_modes_are_rejected_before_drive(source_type, mode):
    drive = FakeDrive()
    name = "document.pdf" if source_type == "pdf" else "document.xlsx"
    with TestClient(create_app(certificate_storage=drive.storage())) as client:
        response = client.post("/api/certificates", files={source_type: (name, b"invalid")},
                               data={"modoPdf": mode})
    assert response.status_code == 422
    assert drive.token_requests == 0 and drive.writes == []


@pytest.mark.parametrize("title,expected", [
    ("INFORME TÉCNICO N° IT-042-2026", "report"),
    ("Informe técnico N.º QCP-2026-0002", "report"),
    ("CERTIFICADO DE CALIBRACIÓN", "certificate"),
    ("CERTIFICADO N° QCP-2026-0002", "certificate"),
    ("Certificado de ensayo\nReferencia al informe técnico anterior.", "certificate"),
    ("INFORME TÉCNICO\nCERTIFICADO DE CALIBRACIÓN", "review"),
    ("CERTIFICADO DE CALIBRACIÓN\nINFORME TÉCNICO", "review"),
    ("INFORME TÉCNICO - CERTIFICADO DE CALIBRACIÓN", "review"),
    ("Ver informe técnico de mantenimiento", "review"),
    ("INFORME", "review"),
    ("RESULTADOS", "review"),
])
def test_only_unambiguous_headings_are_automatic(title, expected):
    assert classify_pdf(report_pdf(title)) == expected


def test_pdf_inspection_and_mixed_batch_publish_only_the_certificate():
    drive = FakeDrive()
    report = {"pdf": ("CERTIFICADO.pdf", report_pdf("Informe técnico"))}
    certificate = {"pdf": ("Informe técnico.pdf", certificate_pdf())}
    ambiguous = {"pdf": ("Informe técnico de calibración.pdf", report_pdf("RESULTADOS"))}
    with TestClient(create_app(certificate_storage=drive.storage())) as client:
        choices = client.get("/api/config").json()["certificateBackgrounds"]
        assert [choice["value"] for choice in choices] == ["acreditado", "no_acreditado"]
        for files, expected in [(report, "report"), (certificate, "certificate"), (ambiguous, "review")]:
            inspected = client.post("/api/pdf/inspect", files=files)
            assert inspected.json() == {"kind": expected}
            assert inspected.headers["cache-control"] == "no-store"
        for data in [{}, {"tipoCertificado": "acreditado"}]:
            blocked = client.post("/api/certificates", files=ambiguous, data=data)
            assert blocked.status_code == 422
            assert "Revisa el PDF" in blocked.json()["detail"]
        for files, mode in [(report, "auto"), (ambiguous, "report")]:
            direct = client.post("/api/certificates", files=files, data={"modoPdf": mode})
            assert direct.status_code == 200
            assert direct.headers["x-pdf-kind"] == "report"
            assert direct.headers["x-background-pages"] == "2"
            with pymupdf.open(stream=direct.content, filetype="pdf") as doc:
                assert verify_letterhead(doc, load_letterhead(REPORT_BACKGROUND), preserve_page_size=True) == [1, 2]
                assert all([link.get("uri") for link in page.get_links()] == ["https://example.com/keep-link"]
                           for page in doc)
        assert drive.token_requests == 0 and drive.writes == [] and set(drive.files) == {ROOT}
        issued = client.post("/api/certificates", files=certificate, data={"tipoCertificado": "no_acreditado"})
        assert issued.status_code == 201, issued.text
        info = issued.json()
        assert info["certificateType"] == "no_acreditado" and info["stampPages"] == [1]
        assert info["verificationUrl"] == info["driveUrl"]
        assert set(drive.files) == {ROOT, info["driveFileId"]}


def test_empty_and_corrupt_pdfs_never_reach_publication():
    drive = FakeDrive()
    with pymupdf.open() as doc:
        doc.new_page()
        blank = doc.tobytes()
    with TestClient(create_app(certificate_storage=drive.storage())) as client:
        for endpoint in ["/api/pdf/inspect", "/api/certificates"]:
            damaged = client.post(endpoint, files={"pdf": ("test.pdf", b"%PDF-1.7 broken")})
            assert damaged.status_code == 422
            response = client.post(endpoint, files={"pdf": ("certificado.pdf", blank)})
            if endpoint == "/api/pdf/inspect":
                assert response.json() == {"kind": "review"}
            else:
                assert response.status_code == 422
        oversized = client.post("/api/pdf/inspect", content=b"x", headers={"Content-Length": str(19 * 1024 * 1024)})
        assert oversized.status_code == 413
    assert drive.token_requests == 0 and drive.writes == []


def test_reprocessing_a_report_replaces_the_previous_letterhead(synthetic_backgrounds):
    source = report_pdf(background=load_letterhead("acreditado"))
    for _ in range(2):
        result = prepare_document(source, "pdf", "", "")
        assert result.certificate_type == REPORT_BACKGROUND
        with pymupdf.open(stream=result.data, filetype="pdf") as doc:
            assert verify_letterhead(doc, load_letterhead(REPORT_BACKGROUND), preserve_page_size=True) == [1, 2]
            assert all(len(page.get_image_info()) == 2 for page in doc)  # original illustration plus report background
        source = result.data
