"""Vector Starlab watermark based on its non-accredited stationery reference."""

from functools import lru_cache
import math

import pymupdf

from app.pdf import CertificateError


WIDTH, HEIGHT = 595.276, 841.890
LABEL = "STARLAB PERU S.A.C."


def require_background(kind):
    if kind == "acreditado":
        raise CertificateError("Acreditado — Próximamente. Elige No acreditado o conserva el formato del PDF.")
    if kind not in {"preserve", "no_acreditado"}:
        raise CertificateError("Elige un fondo válido de Starlab.")


@lru_cache(maxsize=1)
def background_pdf():
    with pymupdf.open() as doc:
        page = doc.new_page(width=WIDTH, height=HEIGHT)
        page.draw_rect(page.rect, color=None, fill=(1, 1, 1))
        shape = page.new_shape()
        diagonal = math.sqrt(.5)
        for along in range(-10, 11):
            for across in range(-3, 77):
                x = (along * 78 + across * 14) * diagonal
                y = (-along * 78 + across * 14) * diagonal
                if -65 <= x <= WIDTH + 15 and -15 <= y <= HEIGHT + 65:
                    origin = pymupdf.Point(x, y)
                    shape.insert_text(origin, LABEL, fontsize=6.5, fontname="helv",
                                      color=(.52, .58, .56), fill_opacity=.13,
                                      morph=(origin, pymupdf.Matrix(45)))
        shape.commit()
        page.draw_rect(pymupdf.Rect(0, 0, 13, HEIGHT / 2), color=None, fill=(.012, .016, .16))
        page.draw_rect(pymupdf.Rect(0, HEIGHT / 2, 13, HEIGHT), color=None, fill=(0, .61, .40))
        return doc.tobytes(garbage=4, deflate=True, use_objstms=1)


def apply_background(doc):
    # Inspect the original document before adding any watermark text.
    for page in doc:
        if (page.rotation or abs(page.rect.width - WIDTH) > 1
                or abs(page.rect.height - HEIGHT) > 1):
            raise CertificateError("El fondo de Starlab requiere páginas A4 verticales sin giro. Puedes conservar el formato de tu PDF.")
        if any(pymupdf.Rect(image["bbox"]).get_area() > page.rect.get_area() * .9
               and image["width"] > 2 and image["height"] > 2 for image in page.get_image_info()):
            raise CertificateError("El PDF contiene una imagen de página completa. No se reemplazará sin revisar el fondo original.")
        if any(drawing.get("fill") is not None and drawing.get("fill_opacity", 1) >= .99
               and drawing["rect"].get_area() > page.rect.get_area() * .9 for drawing in page.get_drawings()):
            raise CertificateError("Un relleno de página completa taparía el fondo. Revisa el PDF o conserva su formato.")
    with pymupdf.open(stream=background_pdf(), filetype="pdf") as background:
        for page in doc:
            page.show_pdf_page(page.rect, background, 0, overlay=False, keep_proportion=False)
    return tuple(range(1, len(doc) + 1))
