import numpy as np

from conftest import needs_original


@needs_original
def test_ingest_original_audit():
    from ml.preprocessing.ingest_original import load_original

    df, findings, swatches = load_original()
    assert len(df) == 132
    assert df.glucose_mgdl.min() == 62.5 and df.glucose_mgdl.max() == 3500
    assert len(swatches) == 132
    codes = {f.code: f for f in findings}
    # Known defect: row 77 stored b* equals -a* (copy error); recomputed LAB differs.
    assert codes["lab_recompute"].rows == [77]
    assert set(codes["swatch_reused"].rows) == {57, 60}
    assert (df.dE00_stored_vs_recomputed.drop(df.index[df.sheet_row == 77]) < 0.05).all()
    assert np.all(df.hex_from_rgb == df.hex_stored)


@needs_original
def test_baseline_reproduces_notebook():
    from ml.preprocessing.ingest_original import load_original
    from ml.training.baseline import reproduce_notebook

    df, _, _ = load_original()
    res = reproduce_notebook(df, "stored")
    assert res["n_test"] == 27
    assert abs(res["mse"] - 14419.42) < 0.01
    assert round(res["r2"], 3) == 0.985
