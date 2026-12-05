from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
XLSX = REPO / "data" / "original" / "Color Data [FINAL].xlsx"
PROCESSED_CSV = REPO / "data" / "processed" / "original_strips.csv"

needs_original = pytest.mark.skipif(
    not XLSX.exists(), reason="original spreadsheet not present (gitignored); copy it into data/original/"
)
