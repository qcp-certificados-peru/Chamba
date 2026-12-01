"""Synthetic Starlab QR layouts; no customer files or Drive writes."""

from io import BytesIO

from PIL import Image, ImageDraw
import pymupdf
import pytest
import qrcode
import zxingcpp

from app.pdf import CertificateError
from app.starlab_pdf import prepare_starlab_pdf


URL = "https://drive.google.com/file/d/SYNTHETIC_STARLAB_SIN_VALIDEZ/view"
OLD_URL = "https://drive.google.com/file/d/OLD_SYNTHETIC_SIN_VALIDEZ/view"


def source_pdf(*, pages=2, guides=1, blocker=None):
    signature = Image.new("RGB", (100, 36), "white")
    draw = ImageDraw.Draw(signature)
    draw.line((5, 25, 35, 10, 60, 25, 95, 8), fill="blue", width=2)
    buffer = BytesIO()
    signature.save(buffer, format="PNG")
    with pymupdf.open() as doc:
        for index in range(pages):
            page = doc.new_page(width=595.276, height=841.890)
            page.insert_text(
                (48, 170),
                f"STARLAB SYNTHETIC {index + 1} - SIN VALIDEZ",
                fontsize=12,
            )
            page.insert_text(
                (48, 195),
                "Medicion: 12,5. Contenido que debe conservarse.",
                fontsize=10,
            )
            page.draw_rect(
                pymupdf.Rect(48, 220, 540, 450),
                color=(0, 0, 0),
                width=0.7,
            )
            if index == 0:
                for number in range(guides):
                    page.insert_text(
                        (335, 70 + number * 50),
                        "Escanee este QR",
                        fontsize=10,
                    )
                page.insert_image(
                    pymupdf.Rect(430, 520, 530, 556),
                    stream=buffer.getvalue(),
                )
                if blocker == "text":
                    page.insert_text(
                        (270, 90), "NO CUBRIR", fontsize=10
                    )
                elif blocker == "line":
                    page.draw_line(
                        (260, 90), (332, 90),
                        color=(0, 0, 0), width=1,
                    )
        return doc.tobytes()


def assert_qr(data, *, page_index=0):
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        links = [
            (index, link)
            for index, page in enumerate(doc)
            for link in page.get_links()
            if link.get("uri") == URL
        ]
        assert len(links) == 1
        index, link = links[0]
        assert index == page_index
        area = pymupdf.Rect(link["from"])
        assert abs(area.width - area.height) < 0.01
        assert doc[index].rect.contains(area)
        pixels = doc[index].get_pixmap(
            matrix=pymupdf.Matrix(3, 3), clip=area
        )
        image = Image.open(BytesIO(pixels.tobytes("png")))
        decoded = zxingcpp.read_barcodes(
            image, formats=zxingcpp.BarcodeFormat.QRCode
        )
        assert [code.text for code in decoded] == [URL]
        return area


def assert_source_content(before_data, after_data, *, same_paint=False):
    with pymupdf.open(stream=before_data, filetype="pdf") as before, \
            pymupdf.open(stream=after_data, filetype="pdf") as after:
        for index, original in enumerate(before):
            final = after[index]
            assert final.rect == original.rect
            assert final.rotation == original.rotation
            expected_words = {
                tuple(word[:5]) for word in original.get_text("words")
            }
            actual_words = {
                tuple(word[:5]) for word in final.get_text("words")
            }
            assert expected_words <= actual_words
            expected_images = {
                image["digest"]
                for image in original.get_image_info(hashes=True)
            }
            actual_images = {
                image["digest"]
                for image in final.get_image_info(hashes=True)
            }
            assert expected_images <= actual_images
            if same_paint:
                clip = (
                    pymupdf.Rect(35, 150, 555, 810)
                    if index == 0 else original.rect
                )
                assert (
                    original.get_pixmap(clip=clip).samples
                    == final.get_pixmap(clip=clip).samples
                )


def test_upper_guide_preserves_pages_text_signature_and_body_render():
    source = source_pdf()
    result = prepare_starlab_pdf(source, URL)
    assert result.original_pages == 2
    assert result.qr_page == 1
    assert result.appended is False
    assert result.background_pages == ()
    with pymupdf.open(stream=result.data, filetype="pdf") as doc:
        assert len(doc) == 2
    area = assert_qr(result.data)
    assert area.y1 < 150
    assert_source_content(source, result.data, same_paint=True)


@pytest.mark.parametrize("blocker", ["text", "line"])
def test_occupied_upper_slot_is_an_error_instead_of_an_added_page(blocker):
    source = source_pdf(blocker=blocker)
    with pytest.raises(CertificateError, match="espacio|línea|cuadro"):
        prepare_starlab_pdf(source, URL)
    with pymupdf.open(stream=source, filetype="pdf") as doc:
        assert len(doc) == 2


def test_ambiguous_guides_are_an_error_instead_of_an_added_page():
    source = source_pdf(guides=2)
    with pytest.raises(CertificateError, match="una sola indicación"):
        prepare_starlab_pdf(source, URL)


def test_vector_background_is_added_after_layout_and_qr_stays_readable(
    monkeypatch,
):
    from app import starlab_backgrounds

    calls = []

    def vector_background(doc):
        calls.append(len(doc))
        for page in doc:
            page.draw_rect(
                pymupdf.Rect(0, 0, 10, page.rect.height),
                color=None,
                fill=(0.02, 0.02, 0.2),
                overlay=False,
            )
            page.insert_text(
                (260, 80), "STARLAB PERU S.A.C.",
                fontsize=11, color=(0.85, 0.85, 0.85),
                overlay=False,
            )
            page.insert_text(
                (260, 108), "STARLAB PERU S.A.C.",
                fontsize=11, color=(0.85, 0.85, 0.85),
                overlay=False,
            )
        return list(range(1, len(doc) + 1))

    monkeypatch.setattr(
        starlab_backgrounds, "apply_background", vector_background
    )
    source = source_pdf()
    result = prepare_starlab_pdf(source, URL, "no_acreditado")
    assert calls == [2]
    assert result.appended is False
    assert result.background_pages == (1, 2)
    assert_qr(result.data)
    assert_source_content(source, result.data)


def test_no_guide_keeps_explicit_legacy_fallback():
    source = source_pdf(guides=0)
    result = prepare_starlab_pdf(source, URL)
    assert result.appended is True
    assert result.original_pages == 2
    assert result.qr_page == 3
    with pymupdf.open(stream=result.data, filetype="pdf") as doc:
        assert len(doc) == 3
        assert "STARLAB PERU S.A.C." in doc[2].get_text()
    area = assert_qr(result.data, page_index=2)
    assert area == pymupdf.Rect(48, 200, 204, 356)
    assert_source_content(source, result.data, same_paint=True)


def test_guided_pdf_can_keep_one_hundred_pages():
    source = source_pdf(pages=100)
    result = prepare_starlab_pdf(source, URL)
    assert result.appended is False
    with pymupdf.open(stream=result.data, filetype="pdf") as doc:
        assert len(doc) == 100
    assert_qr(result.data)


def test_legacy_fallback_cannot_exceed_one_hundred_pages():
    source = source_pdf(pages=100, guides=0)
    with pytest.raises(CertificateError, match="99"):
        prepare_starlab_pdf(source, URL)


def with_existing_qr(source, *, shared=False):
    buffer = BytesIO()
    qrcode.make(OLD_URL).save(buffer, format="PNG")
    area = pymupdf.Rect(263, 52, 329, 118)
    with pymupdf.open(stream=source, filetype="pdf") as doc:
        xref = doc[0].insert_image(area, stream=buffer.getvalue())
        doc[0].insert_link({
            "kind": pymupdf.LINK_URI,
            "from": area,
            "uri": OLD_URL,
        })
        if shared:
            doc[1].insert_image(area, xref=xref)
        return doc.tobytes()


def test_existing_unique_qr_is_replaced_without_an_added_page():
    source = with_existing_qr(source_pdf())
    result = prepare_starlab_pdf(source, URL)
    assert result.appended is False
    assert_qr(result.data)
    with pymupdf.open(stream=result.data, filetype="pdf") as doc:
        assert len(doc) == 2
        assert not any(
            link.get("uri") == OLD_URL
            for page in doc for link in page.get_links()
        )
        assert any(
            image["bbox"][1] >= 500
            for image in doc[0].get_image_info()
        ), "The unrelated synthetic signature must remain"


def test_existing_qr_shared_with_another_page_is_not_deleted_globally():
    source = with_existing_qr(source_pdf(), shared=True)
    with pytest.raises(CertificateError, match="comparte"):
        prepare_starlab_pdf(source, URL)


def test_accredited_background_is_still_upcoming():
    with pytest.raises(CertificateError, match="Próximamente"):
        prepare_starlab_pdf(source_pdf(), URL, "acreditado")
