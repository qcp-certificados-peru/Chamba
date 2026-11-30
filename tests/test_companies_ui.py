"""Exercise company selection and its complete PDF queue with native FormData."""

from pathlib import Path
import subprocess


def test_company_selection_preserves_quality_and_scopes_starlab():
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(["node", str(root / "tests" / "companies_ui.cjs")],
                            cwd=root, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
