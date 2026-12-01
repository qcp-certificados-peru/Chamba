"""Place Starlab verification codes in the certificate's upper header."""

from dataclasses import dataclass
from io import BytesIO
import re

from PIL import Image
import pymupdf
import qrcode
import zxingcpp

from app.pdf import CertificateError, MAX_PAGES, _template_guides, pdf_save_options
from app.pdf_images import clear_image_paint
from app.pdf_qr import instruction_block
from app.starlab_backgrounds import apply_starlab_background, verify_starlab_background


HEADER_QR_MIN_SIZE = 48  # PDF points, including the quiet zone.
HEADER_QR_MAX_SIZE = 85
HEADER_VERTICAL_TOLERANCE = 6


@dataclass
class StarlabPDF:
    data: bytes
    original_pages: int
    qr_pages: tuple[int, ...]
    warnings: tuple[str, ...] = ()

    @property
    def qr_page(self):
        return self.qr_pages[0]


def _decode_pixels(pixels):
    with Image.open(BytesIO(pixels.tobytes("png"))) as image:
        return [code.text for code in zxingcpp.read_barcodes(image, formats=zxingcpp.BarcodeFormat.QRCode)]


def _decode(page, area):
    return _decode_pixels(page.get_pixmap(matrix=pymupdf.Matrix(3, 3), clip=area))


def _remove_links(doc, page, removed):
    # Delete only these page references. MuPDF can deduplicate Link objects
    # across pages and Page.delete_link also destroys the shared object.
    kind, annotations = doc.xref_get_key(page.xref, "Annots")
    if kind == "xref":
        annotations = doc.xref_object(int(annotations.split()[0])).strip()
    if not re.fullmatch(r"\[\s*(?:(?:\d+\s+\d+\s+R)\s*)*\]", annotations):
        raise CertificateError("No se pudieron reemplazar los enlaces anteriores del QR de Starlab.")
    refs = re.findall(r"(\d+)\s+(\d+)\s+R", annotations)
    remaining = " ".join(f"{xref} {generation} R" for xref, generation in refs if int(xref) not in removed)
    doc.xref_set_key(page.xref, "Annots", f"[{remaining}]")


def _free_header_slot(area, bounds, occupied, *, adjustable):
    candidates = [area]
    if adjustable:
        # Keep the QR flush with the bottom of the guide if its top meets
        # a nearby logo. All candidates keep the same gap to the text.
        for step in range(1, 2 * HEADER_VERTICAL_TOLERANCE + 1):
            inset = step / 2
            if area.width - inset < HEADER_QR_MIN_SIZE:
                break
            candidates.append(area + (inset, inset, 0, 0))
        for distance in range(1, HEADER_VERTICAL_TOLERANCE + 1):
            candidates.extend((area + (0, distance, 0, distance),
                               area + (0, -distance, 0, -distance)))
    for candidate in candidates:
        if bounds.contains(candidate) and not any(candidate.intersects(other) for other in occupied):
            return candidate
    return None


def _header_qrs(doc, image, url):
    """Replace all and only QR paints in the upper-left guides' slots."""
    images = [page.get_image_info(xrefs=True) for page in doc]
    slots, replaceable = {}, {}
    obsolete_links = {}
    for index, page in enumerate(doc):
        guides = [area for area in _template_guides(page) if area.y0 < page.rect.height * .27]
        if not guides:
            continue
        if len(guides) != 1 or page.rotation:
            raise CertificateError(f"El encabezado debe tener una sola guía de QR y estar sin giro en la página {index + 1}.")
        guide = guides[0]
        block = instruction_block(page, guide)
        candidates = {}
        for info in images[index]:
            area = pymupdf.Rect(info["bbox"])
            if (info["xref"] and 35 <= area.width <= HEADER_QR_MAX_SIZE + .1
                    and abs(area.width - area.height) < 2
                    and -1 <= guide.x0 - area.x1 <= 15 and area.y0 < block.y1 and block.y0 < area.y1
                    and page.rect.contains(area)):
                candidates.setdefault(tuple(area), set()).add(info["xref"])
        decoded = []
        for bounds, candidate_xrefs in candidates.items():
            candidate = pymupdf.Rect(bounds)
            codes = _decode(page, candidate)
            if len(codes) == 1:
                matching = {xref for xref in candidate_xrefs
                            if _decode_pixels(pymupdf.Pixmap(doc, xref)) == codes}
                if matching:
                    decoded.append((candidate, codes[0], matching))
        if len(decoded) > 1:
            raise CertificateError(f"Hay más de un QR junto a la guía de la página {index + 1}.")
        if decoded:
            area, old_url, xrefs = decoded[0]
            replaceable[index] = (old_url, xrefs)
        else:
            size = min(HEADER_QR_MAX_SIZE, max(HEADER_QR_MIN_SIZE, block.height))
            x = guide.x0 - size - 5
            y = (block.y0 + block.y1 - size) / 2
            area = pymupdf.Rect(x, y, x + size, y + size)
        slots[index] = area
    if not slots:
        return slots
    if 0 not in slots:
        raise CertificateError("La primera página necesita una guía de QR en el encabezado.")
    old_xrefs = {xref for _, xrefs in replaceable.values() for xref in xrefs}
    for index, page in enumerate(doc):
        old_url, xrefs = replaceable.get(index, (None, set()))
        for info in images[index]:
            xref, area = info["xref"], pymupdf.Rect(info["bbox"])
            if xref in old_xrefs and (xref not in xrefs or area != slots[index]):
                raise CertificateError("El QR anterior también se usa fuera del espacio de verificación de Starlab.")
        if index not in slots:
            continue
        area = slots[index]
        links = page.get_links()
        link_tolerance = area + (-.25, -.25, .25, .25)
        obsolete_links[index] = {link["xref"] for link in links
                                  if link["xref"] > 0 and link_tolerance.contains(link["from"])
                                  and old_url is not None and link.get("uri") == old_url}
        occupied = [pymupdf.Rect(word[:4]) for word in page.get_text("words")]
        occupied.extend(pymupdf.Rect(info["bbox"]) for info in images[index]
                        if info["xref"] not in xrefs and
                        (not xrefs or (pymupdf.Rect(info["bbox"]) & page.rect).get_area()
                         < .9 * page.rect.get_area()))
        occupied.extend(pymupdf.Rect(link["from"]) for link in links if link["xref"] not in obsolete_links[index])
        occupied.extend(annotation.rect for annotation in (page.annots() or []))
        occupied.extend(widget.rect for widget in (page.widgets() or []))
        occupied.extend(drawing["rect"] for drawing in page.get_drawings()
                        if drawing.get("color") is not None
                        or (drawing.get("fill") is not None and min(drawing["fill"]) < .9))
        free = _free_header_slot(area, page.rect, occupied, adjustable=index not in replaceable)
        if free is None:
            raise CertificateError(f"El espacio del QR en el encabezado de la página {index + 1} está ocupado.")
        slots[index] = free
    for xref in old_xrefs:
        clear_image_paint(doc, xref)
    for index, area in slots.items():
        page = doc[index]
        if obsolete_links[index]:
            _remove_links(doc, page, obsolete_links[index])
        page.insert_image(area, stream=image)
        page.insert_link({"kind": pymupdf.LINK_URI, "from": area, "uri": url})
    return slots


def _append_qr_page(doc, image, verification_url):
    page = doc.new_page(width=595.276, height=841.890)
    page.insert_text((48, 72), "STARLAB PERU S.A.C.", fontsize=21, color=(0.03, 0.32, 0.12))
    page.insert_text((48, 106), "Verificacion del documento", fontsize=15)
    page.insert_textbox(pymupdf.Rect(48, 130, 545, 180),
                        "Las paginas anteriores conservan el formato original. "
                        "Esta hoja adicional contiene el QR del PDF emitido.", fontsize=10)
    area = pymupdf.Rect(48, 200, 204, 356)
    page.insert_image(area, stream=image)
    page.insert_textbox(pymupdf.Rect(226, 220, 535, 310),
                        "Escanea este QR para abrir el documento.\n"
                        "El enlace corresponde a este PDF completo.", fontsize=12)
    page.insert_link({"kind": pymupdf.LINK_URI, "from": area, "uri": verification_url})
    page.insert_text((48, 790), "Starlab - Hoja de verificacion con QR", fontsize=8)
    return {page.number: area}


def prepare_starlab_pdf(data, verification_url, source_type="pdf", background="preserve"):
    warnings = []
    if source_type == "xlsx":
        from app.excel import convert_excel
        converted = convert_excel(data, starlab=True)
        data = converted.pdf
        warnings.extend(converted.warnings)
    if not data.startswith(b"%PDF-"):
        raise CertificateError("El archivo debe ser un PDF válido.")
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except (pymupdf.FileDataError, RuntimeError) as error:
        raise CertificateError("El PDF está dañado o no se puede leer.") from error
    with doc:
        if doc.needs_pass:
            raise CertificateError("El PDF tiene contraseña. Sube una copia sin contraseña de apertura.")
        if not 1 <= len(doc) <= MAX_PAGES:
            raise CertificateError(f"El PDF debe tener entre 1 y {MAX_PAGES} páginas.")
        for page in doc:
            if any(widget.field_type == pymupdf.PDF_WIDGET_TYPE_SIGNATURE
                   for widget in (page.widgets() or [])):
                raise CertificateError("Este PDF tiene un campo de firma digital. No se modificará.")
        original_pages = len(doc)
        buffer = BytesIO()
        qrcode.make(verification_url).save(buffer, format="PNG")
        image = buffer.getvalue()
        slots = _header_qrs(doc, image, verification_url)
        if not slots:
            if source_type != "pdf" or background != "preserve":
                raise CertificateError("Agrega la guía «Escanee este QR» en el encabezado de la primera página.")
            if original_pages == MAX_PAGES:
                raise CertificateError(f"El PDF necesita menos de {MAX_PAGES} páginas para añadir la hoja QR.")
            slots = _append_qr_page(doc, image, verification_url)
            warnings.append("El PDF no tenía una guía de QR en el encabezado. El QR se añadió en una hoja de verificación.")
        if background != "preserve":
            apply_starlab_background(doc, background)
        result = doc.tobytes(garbage=4, deflate=True, use_objstms=1, **pdf_save_options())
    with pymupdf.open(stream=result, filetype="pdf") as final:
        for index, area in slots.items():
            page = final[index]
            linked = [link for link in page.get_links() if link.get("uri") == verification_url
                      and max(abs(a - b) for a, b in zip(link["from"], area)) < .1]
            if len(linked) != 1 or _decode(page, area) != [verification_url]:
                raise CertificateError(f"No se pudo verificar el enlace del QR en la página {index + 1}.")
        if background != "preserve":
            verify_starlab_background(final, background)
    pymupdf.TOOLS.store_shrink(100)
    return StarlabPDF(result, original_pages, tuple(index + 1 for index in slots), tuple(warnings))
