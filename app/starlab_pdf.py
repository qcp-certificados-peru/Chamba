"""Provisional Starlab PDFs: keep the source pages and append a QR sheet."""

from dataclasses import dataclass
from io import BytesIO

import pymupdf
import qrcode

from app.pdf import CertificateError, MAX_PAGES, pdf_save_options


@dataclass
class StarlabPDF:
    data: bytes
    original_pages: int
    qr_page: int


def prepare_starlab_pdf(data, verification_url):
    if not data.startswith(b"%PDF-"):
        raise CertificateError("El archivo debe ser un PDF válido.")
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except (pymupdf.FileDataError, RuntimeError) as error:
        raise CertificateError("El PDF está dañado o no se puede leer.") from error
    with doc:
        if doc.needs_pass:
            raise CertificateError("El PDF tiene contraseña. Sube una copia sin contraseña de apertura.")
        if not 1 <= len(doc) < MAX_PAGES:
            raise CertificateError(f"El PDF debe tener entre 1 y {MAX_PAGES - 1} páginas para añadir la hoja QR.")
        for page in doc:
            if any(widget.field_type == pymupdf.PDF_WIDGET_TYPE_SIGNATURE
                   for widget in (page.widgets() or [])):
                raise CertificateError("Este PDF tiene un campo de firma digital. No se modificará.")
        original_pages = len(doc)
        page = doc.new_page(width=595.276, height=841.890)
        page.insert_text((48, 72), "STARLAB PERU S.A.C.", fontsize=21, color=(0.03, 0.32, 0.12))
        page.insert_text((48, 106), "Verificacion del documento", fontsize=15)
        page.insert_textbox(pymupdf.Rect(48, 130, 545, 180),
                            "Las paginas anteriores conservan el formato original. "
                            "Esta hoja adicional contiene el QR del PDF emitido.", fontsize=10)
        image = BytesIO()
        qrcode.make(verification_url).save(image, format="PNG")
        area = pymupdf.Rect(48, 200, 204, 356)
        page.insert_image(area, stream=image.getvalue())
        page.insert_textbox(pymupdf.Rect(226, 220, 535, 310),
                            "Escanea este QR para abrir el documento.\n"
                            "El enlace corresponde a este PDF completo.", fontsize=12)
        page.insert_link({"kind": pymupdf.LINK_URI, "from": area, "uri": verification_url})
        page.insert_text((48, 790), "Starlab - Hoja de verificacion con QR", fontsize=8)
        result = doc.tobytes(garbage=4, deflate=True, use_objstms=1, **pdf_save_options())
    pymupdf.TOOLS.store_shrink(100)
    return StarlabPDF(result, original_pages, original_pages + 1)
