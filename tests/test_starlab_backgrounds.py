import pymupdf
import pytest

from app import starlab_backgrounds as backgrounds
from app.pdf import CertificateError


def test_starlab_replaces_known_watermark_with_a_vector_underlay(monkeypatch):
    with pymupdf.open() as doc:
        old_background = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 12, 12), False)
        old_background.set_rect(old_background.irect, (225, 225, 225))
        monkeypatch.setattr(backgrounds, "LEGACY_WATERMARKS", {old_background.digest})
        xref = 0
        for index in range(2):
            page = doc.new_page(width=612, height=792)
            # The sample PDF's old watermark extends outside its printable area.
            xref = page.insert_image(pymupdf.Rect(-200, 10, 800, 1000),
                                     pixmap=old_background if not xref else None,
                                     xref=xref, keep_proportion=False)
            page.insert_text((45, 90), f"Hoja {index + 1}")
        backgrounds.apply_starlab_background(doc, backgrounds.NON_ACCREDITED)
        data = doc.tobytes(garbage=4, deflate=True, use_objstms=1)

    with pymupdf.open(stream=data, filetype="pdf") as doc:
        backgrounds.verify_starlab_background(doc, backgrounds.NON_ACCREDITED)
        for index, page in enumerate(doc):
            assert page.rect == pymupdf.Rect(0, 0, 612, 792)
            assert page.get_text().strip() == f"Hoja {index + 1}"
            assert page.get_image_info() == []
            clip = page.get_pixmap(clip=pymupdf.Rect(1, 1, 5, 5))
            assert clip.pixel(0, 0) == pytest.approx((1, 1, 55), abs=1)
        backgrounds.apply_starlab_background(doc, backgrounds.NON_ACCREDITED)
        backgrounds.verify_starlab_background(doc, backgrounds.NON_ACCREDITED)


def test_starlab_rejects_a_full_page_image_with_unknown_contents():
    with pymupdf.open() as doc:
        page = doc.new_page()
        image = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 12, 12), False)
        image.clear_with(127)
        page.insert_image(page.rect, pixmap=image, keep_proportion=False)
        with pytest.raises(CertificateError, match="imagen de página completa"):
            backgrounds.apply_starlab_background(doc, backgrounds.NON_ACCREDITED)


def test_starlab_rejects_content_that_could_hide_the_letterhead():
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.draw_rect(page.rect, color=None, fill=(1, 1, 1))
        with pytest.raises(CertificateError, match="contenido tapa el fondo"):
            backgrounds.apply_starlab_background(doc, backgrounds.NON_ACCREDITED)
