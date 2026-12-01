"""Starlab PDFs: guided QR when present, explicit legacy fallback otherwise."""

from dataclasses import dataclass
from io import BytesIO

from PIL import Image
import pymupdf
import qrcode

from app.pdf import (
    CertificateError,
    MAX_PAGES,
    _insert_template_stamp,
    _template_guides,
    pdf_save_options,
)
from app.pdf_certificate import prepare_qr_slot
from app.pdf_qr import qr_position, verify_template_qr


@dataclass
class StarlabPDF:
    data: bytes
    original_pages: int
    qr_page: int
    appended: bool = True
    background_pages: tuple[int, ...] = ()


def _guided_qr(doc, guide, verification_url):
    """Use the printed guide before any new watermark text is inserted."""
    page = doc[0]
    if page.rotation:
        raise CertificateError(
            "La primera página de Starlab debe estar sin giro para colocar el QR."
        )

    code = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        border=4,
        box_size=8,
    )
    code.add_data(verification_url)
    code.make(fit=True)
    image = code.make_image(
        fill_color="black", back_color="white"
    ).convert("RGBA")

    # Match the existing guide alignment, which measures the visible square.
    padding = code.border * code.box_size
    alpha = Image.new("L", image.size, 0)
    alpha.paste(
        255,
        (padding, padding, image.width - padding, image.height - padding),
    )
    image.putalpha(alpha)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    qr = buffer.getvalue()

    area = qr_position(page, guide, qr)

    # Check vector borders, annotations and links, and remove only a decoded
    # QR that is used in this one position.
    prepare_qr_slot(doc, guide, qr)

    # Keep the quiet zone white when the watermark is added behind the page.
    # The shared inserter still checks source text and images.
    page.draw_rect(area, color=None, fill=(1, 1, 1), overlay=True)
    area = _insert_template_stamp(
        page, guide, qr, None, verification_url
    )
    return area, qr


def _append_legacy_qr(doc, verification_url):
    """Preserve the existing fallback layout and QR rendering."""
    page = doc.new_page(width=595.276, height=841.890)
    page.insert_text(
        (48, 72),
        "STARLAB PERU S.A.C.",
        fontsize=21,
        color=(0.03, 0.32, 0.12),
    )
    page.insert_text(
        (48, 106), "Verificacion del documento", fontsize=15
    )
    page.insert_textbox(
        pymupdf.Rect(48, 130, 545, 180),
        "Las paginas anteriores conservan el formato original. "
        "Esta hoja adicional contiene el QR del PDF emitido.",
        fontsize=10,
    )
    image = BytesIO()
    qrcode.make(verification_url).save(image, format="PNG")
    area = pymupdf.Rect(48, 200, 204, 356)
    page.insert_image(area, stream=image.getvalue())
    page.insert_textbox(
        pymupdf.Rect(226, 220, 535, 310),
        "Escanea este QR para abrir el documento.\n"
        "El enlace corresponde a este PDF completo.",
        fontsize=12,
    )
    page.insert_link({
        "kind": pymupdf.LINK_URI,
        "from": area,
        "uri": verification_url,
    })
    page.insert_text(
        (48, 790), "Starlab - Hoja de verificacion con QR", fontsize=8
    )


def prepare_starlab_pdf(
    data, verification_url, background_type="preserve"
):
    if background_type == "acreditado":
        raise CertificateError("Acreditado — Próximamente.")
    if background_type not in {"preserve", "no_acreditado"}:
        raise CertificateError("Elige un fondo válido de Starlab.")
    if not data.startswith(b"%PDF-"):
        raise CertificateError("El archivo debe ser un PDF válido.")
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except (pymupdf.FileDataError, RuntimeError) as error:
        raise CertificateError(
            "El PDF está dañado o no se puede leer."
        ) from error

    with doc:
        if doc.needs_pass:
            raise CertificateError(
                "El PDF tiene contraseña. Sube una copia sin contraseña "
                "de apertura."
            )
        if not 1 <= len(doc) <= MAX_PAGES:
            raise CertificateError(
                f"El PDF debe tener entre 1 y {MAX_PAGES} páginas."
            )
        for page in doc:
            if any(
                widget.field_type == pymupdf.PDF_WIDGET_TYPE_SIGNATURE
                for widget in (page.widgets() or [])
            ):
                raise CertificateError(
                    "Este PDF tiene un campo de firma digital. "
                    "No se modificará."
                )

        original_pages = len(doc)
        guides = _template_guides(doc[0])
        if len(guides) > 1:
            raise CertificateError(
                "Deja una sola indicación Escanee este QR en la primera "
                "página de Starlab."
            )

        area = qr = None
        appended = not guides
        if guides:
            # A recognized template must not silently gain an extra page.
            area, qr = _guided_qr(doc, guides[0], verification_url)
            qr_page = 1
        else:
            if original_pages >= MAX_PAGES:
                raise CertificateError(
                    f"El PDF sin indicación de QR debe tener entre 1 y "
                    f"{MAX_PAGES - 1} páginas para añadir la hoja QR."
                )
            _append_legacy_qr(doc, verification_url)
            qr_page = original_pages + 1

        background_pages = ()
        if background_type == "no_acreditado":
            from app.starlab_backgrounds import apply_background

            # Layout checks finished before adding the watermark text.
            background_pages = tuple(apply_background(doc))

        result = doc.tobytes(
            garbage=4,
            deflate=True,
            use_objstms=1,
            **pdf_save_options(),
        )

    if not appended:
        with pymupdf.open(stream=result, filetype="pdf") as final:
            if len(final) != original_pages:
                raise CertificateError(
                    "La colocación del QR cambió la paginación de Starlab."
                )
            # Avoid re-detecting the instruction block among watermark text.
            # Alignment was checked on the source PDF.
            verify_template_qr(final, area, verification_url, qr)

    pymupdf.TOOLS.store_shrink(100)
    return StarlabPDF(
        result,
        original_pages,
        qr_page,
        appended,
        background_pages,
    )
