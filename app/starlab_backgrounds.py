"""Starlab letterhead, applied as a vector underlay to the original pages."""

from functools import lru_cache
from hashlib import sha256

import pymupdf

from app.backgrounds import ASSETS, POSITION_TOLERANCE
from app.pdf import CertificateError
from app.pdf_images import clear_image_paint


NON_ACCREDITED = "non-accredited"
LETTERHEAD = ASSETS / "starlab-no-acreditado.pdf"
LETTERHEAD_SHA256 = "81527c80cf37f238bb24d2029f1b37e09131262d2916d78e0732bfbc4db7cbde"
# The MV-017 PDF export recompressed the watermark from the original workbook.
LEGACY_WATERMARKS = {
    bytes.fromhex("c746bed9949bd548efbbaa4bf83c07d7"),
    bytes.fromhex("4b1c9df518b2f8f661f9f5e72e145805"),
}
UNDERLAY_KEY = "StarlabLetterhead"


def starlab_background_choices() -> list[dict]:
    return [
        {"value": "accredited", "label": "Acreditado", "available": False},
        {"value": NON_ACCREDITED, "label": "No acreditado", "available": LETTERHEAD.is_file()},
    ]


def require_starlab_background(kind: str) -> str:
    if kind == "preserve":
        return kind
    if kind == "accredited" or (kind == NON_ACCREDITED and not LETTERHEAD.is_file()):
        raise CertificateError("El fondo seleccionado de Starlab todavía no está disponible.")
    if kind != NON_ACCREDITED:
        raise CertificateError("Selecciona un fondo de Starlab disponible o conserva el original.")
    return kind


@lru_cache(maxsize=1)
def _letterhead() -> tuple[bytes, bytes]:
    try:
        data = LETTERHEAD.read_bytes()
        if sha256(data).hexdigest() == LETTERHEAD_SHA256:
            with pymupdf.open(stream=data, filetype="pdf") as source:
                return data, source[0].read_contents()
    except (OSError, ValueError, pymupdf.FileDataError) as exc:
        raise CertificateError("No se pudo leer el fondo de Starlab.") from exc
    raise CertificateError("El fondo de Starlab cambió o está dañado.")


def _underlays(page: pymupdf.Page, contents: bytes) -> set[int]:
    doc = page.parent
    matched = set()
    for wrapper, _, parent, _ in page.get_xobjects():
        if parent:
            continue
        # Read show_pdf_page's reference directly. MuPDF may omit nested forms
        # from get_xobjects after garbage collection deduplicates resources.
        kind, value = doc.xref_get_key(wrapper, "Resources/XObject/fullpage")
        if kind == "xref":
            xref = int(value.split()[0])
            if doc.xref_get_key(xref, UNDERLAY_KEY) == ("bool", "true") and doc.xref_stream(xref) == contents:
                matched.add(xref)
    return matched


def _covers_page(page: pymupdf.Page, area: pymupdf.Rect) -> bool:
    return (page.rect & area).get_area() > page.rect.get_area() * 0.9


def apply_starlab_background(doc: pymupdf.Document, kind: str) -> None:
    if require_starlab_background(kind) == "preserve":
        return
    data, contents = _letterhead()
    replace = set()
    for page in doc:
        if page.rotation or page.rect.width >= page.rect.height:
            raise CertificateError("El fondo de Starlab requiere páginas verticales sin giro.")
        replace.update(_underlays(page, contents))
        for image in page.get_image_info(hashes=True, xrefs=True):
            covers = _covers_page(page, pymupdf.Rect(image["bbox"]))
            if image["digest"] in LEGACY_WATERMARKS:
                if not covers or not image["xref"]:
                    raise CertificateError("No se pudo reemplazar el fondo anterior de Starlab con seguridad.")
                replace.add(image["xref"])
            elif covers and image["width"] > 2 and image["height"] > 2:
                raise CertificateError("Una imagen de página completa tapa el fondo de Starlab. Revisa la plantilla.")
    for xref in replace:
        clear_image_paint(doc, xref)

    with pymupdf.open(stream=data, filetype="pdf") as source:
        for page in doc:
            if any(drawing.get("fill") is not None and drawing.get("fill_opacity", 1) >= 0.99
                   and _covers_page(page, drawing["rect"]) for drawing in page.get_drawings()):
                raise CertificateError("El contenido tapa el fondo de Starlab. Revisa la plantilla.")
            xref = page.show_pdf_page(page.rect, source, overlay=False, keep_proportion=False)
            doc.xref_set_key(xref, UNDERLAY_KEY, "true")
    verify_starlab_background(doc, kind)


def verify_starlab_background(doc: pymupdf.Document, kind: str) -> None:
    if require_starlab_background(kind) == "preserve":
        return
    _, contents = _letterhead()
    for page in doc:
        paint = page.get_bboxlog()
        if (len(_underlays(page, contents)) != 1 or not paint or paint[0][0] != "fill-path"
                or any(abs(actual - expected) > POSITION_TOLERANCE
                       for actual, expected in zip(paint[0][1], page.rect))):
            raise CertificateError(f"La página {page.number + 1} no tiene el fondo de Starlab detrás del contenido.")
