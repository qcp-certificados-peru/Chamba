"""Classify Quality PDFs from the first page, before allocating a publication."""

import re
import unicodedata

import pymupdf

from app.pdf import CertificateError, open_pdf


PDF_MODES = {"auto", "report", "background", "certificate"}
PDF_MODE_ERROR = "Elige Automático, Informe técnico, Solo fondo o Certificado."
REVIEW_ERROR = ("Revisa el PDF y elige Informe técnico, Certificado o Solo fondo. "
                "Para emitir con fondo y QR se necesita una única indicación «Escanee este QR».")

# Match the start of a printed line, including headings wrapped across lines.
# A code, a filename or a reference in the middle of a paragraph is not a title.
_SERVICE = r"(?:mantenimiento|calibracion|calificacion)\b"
_NUMBER = r"(?:n(?:ro|umero|o)?\b\.?[ \t]*[°o.:]?|#)?[ \t]*(?:[a-z]+[- ])?\d"
_TITLE_END = rf"(?=[ \t]*(?:$|[:–—-]|de\b|{_SERVICE}|{_NUMBER}))"
_REPORT = re.compile(
    rf"^[ \t]*informe[\s:–—-]+(?:tecnico\b{_TITLE_END}|(?:de\s+)?{_SERVICE})",
    re.MULTILINE,
)
_CERTIFICATE = re.compile(rf"^[ \t]*certificado\b{_TITLE_END}", re.MULTILINE)
_QR_GUIDE = re.compile(r"\bescane\w*\s+(?:este\s+)?qr\b|\bcodigo\s+qr\b")


def classify_pdf(data: bytes) -> str:
    try:
        with open_pdf(data) as doc:
            text = doc[0].get_text("text", sort=True)
    except (pymupdf.FileDataError, RuntimeError) as exc:
        raise CertificateError("No se pudo leer el contenido del PDF.") from exc
    text = "".join(char for char in unicodedata.normalize("NFKD", text.lower())
                   if not unicodedata.combining(char))
    # Two titles joined on the same line are conflicting signals too.
    text = re.sub(r"[ \t]+[|/–—-][ \t]+(?=informe\b|certificado\b)", "\n", text)
    report = _REPORT.search(text)
    certificate = _CERTIFICATE.search(text) or (
        _QR_GUIDE.search(text) and re.search(r"\bcertificado\b", text))
    if report and not certificate:
        return "report"
    if certificate and not report:
        return "certificate"
    return "review"


def resolve_pdf_mode(data: bytes) -> str:
    mode = classify_pdf(data)
    if mode == "review":
        raise CertificateError(REVIEW_ERROR)
    return mode


def is_technical_report(data: bytes) -> bool:
    try:
        return classify_pdf(data) == "report"
    except CertificateError:
        return False
