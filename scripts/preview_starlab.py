"""Render only a fixed synthetic, invalid certificate for the PR review."""

import base64
from pathlib import Path

import pymupdf

from app.starlab_pdf import prepare_starlab_pdf


def main():
    directory = Path(".artifacts/starlab")
    directory.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as doc:
        for number in (1, 2):
            page = doc.new_page()
            if number == 1:
                page.insert_text((440, 70), "Escanee este QR", fontsize=8)
                page.insert_text((440, 83), "para consultar", fontsize=8)
            page.insert_text((50, 150), "PRUEBA SIN VALIDEZ - STARLAB", fontsize=18)
            page.insert_text((50, 185), "Documento ficticio para revisar el fondo y la posicion del QR.", fontsize=10)
            page.insert_text((50, 215), "No corresponde a una calibracion ni a un cliente real.", fontsize=10)
            page.insert_text((50, 740), f"Pagina {number} de 2 - PRUEBA SIN VALIDEZ", fontsize=9)
        source = doc.tobytes()
    result = prepare_starlab_pdf(source, "https://example.com/STARLAB-SIN-VALIDEZ", "no_acreditado")
    (directory / "STARLAB-PRUEBA-SIN-VALIDEZ.pdf").write_bytes(result.data)
    with pymupdf.open(stream=result.data, filetype="pdf") as doc:
        assert len(doc) == 2 and not result.appended
        for index, page in enumerate(doc):
            picture = page.get_pixmap(matrix=pymupdf.Matrix(.85, .85)).tobytes("png")
            (directory / f"pagina-{index+1}.png").write_bytes(picture)
            print(f"STARLAB_PREVIEW_{index+1}=" + base64.b64encode(picture).decode(), flush=True)
        zoom = doc[0].get_pixmap(matrix=pymupdf.Matrix(6, 6),
                                  clip=pymupdf.Rect(220, 350, 300, 430)).tobytes("png")
        (directory / "detalle-marca-de-agua.png").write_bytes(zoom)
        print("STARLAB_ZOOM=" + base64.b64encode(zoom).decode(), flush=True)


if __name__ == "__main__":
    main()
