"""Exercise the complete upload script with native FormData and binary responses."""

from pathlib import Path
import subprocess
from zipfile import ZipFile


def test_pdf_mode_selection_download_and_retry(tmp_path):
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(["node", str(root / "tests" / "pdf_modes_ui.cjs"), str(tmp_path)],
                            cwd=root, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    files = [(f"Perú {i}.pdf", f"Perú {i}.pdf") for i in range(22)]
    files.extend([("PERÚ 1 (2).pdf", "PERÚ 1.pdf"), ("anexo.pdf", "../anexo.pdf")])
    for archive, entries in [
        ("partial.zip", files[1:]),
        ("complete.zip", files + [("review.pdf", "review.pdf")]),
        ("new.zip", [("next.pdf", "next.pdf")]),
    ]:
        with ZipFile(tmp_path / archive) as output:
            assert output.testzip() is None
            assert output.namelist() == [name for name, _ in entries]
            for name, source in entries:
                assert output.read(name) == f"%PDF-1.7\n{source}".encode()
