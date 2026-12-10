import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from integrate import (  # noqa: E402
    SampleSheetError,
    align,
    bh_fdr,
    correlate,
    load_measures,
    load_sample_sheet,
    usage_by_animal,
    usage_by_session,
)


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text)
    return p


# ── Sample sheet / measures validation ────────────────────────────────────────

def test_sample_sheet_normalises_headers(tmp_path):
    p = _write(tmp_path, "s.csv", "Session, Animal ID ,Timepoint\ns1, m1 ,7dpi\ns2,m2,7dpi\n")
    df = load_sample_sheet(p)
    assert list(df.columns) == ["session", "animal_id", "timepoint"]
    assert df.loc[0, "animal_id"] == "m1"


def test_sample_sheet_reports_all_problems(tmp_path):
    p = _write(tmp_path, "s.csv", "session,group\ns1,a\n")
    with pytest.raises(SampleSheetError) as e:
        load_sample_sheet(p)
    assert any("animal_id" in msg for msg in e.value.problems)


def test_sample_sheet_rejects_duplicate_sessions(tmp_path):
    p = _write(tmp_path, "s.csv", "session,animal_id\ns1,m1\ns1,m2\n")
    with pytest.raises(SampleSheetError, match="more than once"):
        load_sample_sheet(p)


def test_measures_rejects_non_numeric(tmp_path):
    p = _write(tmp_path, "m.csv", "animal_id,rotarod\nm1,12.5\nm2,fell\n")
    with pytest.raises(SampleSheetError, match="non-numeric.*row.*3"):
        load_measures(p)


def test_measures_allows_blanks(tmp_path):
    p = _write(tmp_path, "m.csv", "animal_id,rotarod\nm1,12.5\nm2,\n")
    df = load_measures(p)
    assert np.isnan(df.loc[1, "rotarod"])


# ── Behavior matrices ─────────────────────────────────────────────────────────

def _stats(n_sessions=4, n_syl=3, seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n_sessions):
        u = rng.dirichlet(np.ones(n_syl))
        for s in range(n_syl):
            rows.append({"uuid": f"u{i}", "syllable": s, "usage": u[s], "group": "g"})
    return pd.DataFrame(rows)


def test_usage_by_session_uses_session_names():
    wide = usage_by_session(_stats(), {"u0": "sessA"})
    assert "sessA" in wide.index and "u1" in wide.index
    assert list(wide.columns) == [0, 1, 2]
    np.testing.assert_allclose(wide.sum(axis=1), 1.0)


def test_usage_by_animal_averages_and_reports_missing():
    wide = usage_by_session(_stats())
    sheet = pd.DataFrame({
        "session": ["u0", "u1", "u2", "u_gone"],
        "animal_id": ["m1", "m1", "m2", "m3"],
    })
    per_animal, missing = usage_by_animal(wide, sheet)
    assert missing == ["u_gone"]
    np.testing.assert_allclose(per_animal.loc["m1"], wide.loc[["u0", "u1"]].mean())


def test_usage_by_animal_filters_timepoint():
    wide = usage_by_session(_stats())
    sheet = pd.DataFrame({
        "session": ["u0", "u1", "u2", "u3"],
        "animal_id": ["m1", "m1", "m2", "m2"],
        "timepoint": ["bsl", "7dpi", "bsl", "7dpi"],
    })
    per_animal, _ = usage_by_animal(wide, sheet, timepoint="7dpi")
    assert list(per_animal.index) == [("m1", "7dpi"), ("m2", "7dpi")]


# ── Alignment ─────────────────────────────────────────────────────────────────

def _behavior_tp():
    idx = pd.MultiIndex.from_tuples(
        [("m1", "bsl"), ("m1", "7dpi"), ("m2", "bsl"), ("m2", "7dpi")],
        names=["animal_id", "timepoint"],
    )
    return pd.DataFrame({0: [0.1, 0.2, 0.3, 0.4]}, index=idx)


def test_align_on_animal_and_timepoint():
    meas = pd.DataFrame({"animal_id": ["m1", "m2"], "timepoint": ["7dpi", "7dpi"], "x": [1.0, 2.0]})
    f, v = align(_behavior_tp(), meas)
    assert list(f.index) == [("m1", "7dpi"), ("m2", "7dpi")]
    assert list(v["x"]) == [1.0, 2.0]


def test_align_ambiguous_timepoints_raises():
    meas = pd.DataFrame({"animal_id": ["m1", "m2"], "x": [1.0, 2.0]})
    with pytest.raises(ValueError, match="Pick which timepoint"):
        align(_behavior_tp(), meas)


def test_align_single_timepoint_drops_level():
    beh = _behavior_tp().xs("7dpi", level="timepoint", drop_level=False)
    meas = pd.DataFrame({"animal_id": ["m2", "m1"], "x": [2.0, 1.0]})
    f, v = align(beh, meas)
    assert list(f.index) == list(v.index)
    assert v.loc["m1", "x"] == 1.0


# ── Statistics ────────────────────────────────────────────────────────────────

def test_bh_fdr_matches_reference():
    # Reference values from R: p.adjust(c(0.01, 0.04, 0.03, 0.2), "BH")
    q = bh_fdr(np.array([0.01, 0.04, 0.03, 0.2]))
    np.testing.assert_allclose(q, [0.04, 0.05333333, 0.05333333, 0.2], rtol=1e-6)


def test_bh_fdr_passes_nan_through():
    q = bh_fdr(np.array([0.01, np.nan, 0.02]))
    assert np.isnan(q[1])
    np.testing.assert_allclose(q[[0, 2]], [0.02, 0.02])


def test_correlate_finds_planted_signal():
    rng = np.random.default_rng(1)
    n = 30
    idx = pd.Index([f"m{i}" for i in range(n)], name="animal_id")
    signal = rng.normal(size=n)
    features = pd.DataFrame({0: signal, 1: rng.normal(size=n)}, index=idx)
    measures = pd.DataFrame({"assay": signal * 2 + rng.normal(scale=0.1, size=n)}, index=idx)

    res = correlate(features, measures).set_index("feature")
    assert res.loc[0, "r"] > 0.9 and res.loc[0, "q"] < 0.001
    assert res.loc[1, "q"] > 0.05
    assert (res["n"] == n).all()


def test_correlate_skips_small_n_and_constant():
    idx = pd.Index(["a", "b", "c"], name="animal_id")
    features = pd.DataFrame({0: [1.0, 2.0, 3.0]}, index=idx)
    measures = pd.DataFrame({"x": [3.0, 2.0, 1.0]}, index=idx)
    res = correlate(features, measures, min_n=5)
    assert np.isnan(res.loc[0, "r"]) and res.loc[0, "n"] == 3


def test_measures_accepts_ear_tag_and_skips_text_columns(tmp_path):
    p = _write(tmp_path, "m.csv",
               "mouse_id,ear_tag,treatment,sex,timepoint,rotarod\n"
               "VK_a,29141,CS,Male,BSL,12.5\nVK_b,29142,WMS,Male,BSL,\n")
    df = load_measures(p)
    assert list(df.columns) == ["animal_id", "timepoint", "rotarod"]
    assert df["animal_id"].tolist() == ["29141", "29142"]
    assert df.attrs["id_column"] == "ear_tag"
    assert df.attrs["skipped_columns"] == ["mouse_id", "treatment", "sex"]


def test_measures_uses_mouse_id_without_ear_tag(tmp_path):
    p = _write(tmp_path, "m.csv", "mouse_id,rotarod\nVK_a,1\nVK_b,2\n")
    assert load_measures(p)["animal_id"].tolist() == ["VK_a", "VK_b"]


def test_measures_needs_some_id_column(tmp_path):
    p = _write(tmp_path, "m.csv", "name,rotarod\na,1\n")
    with pytest.raises(SampleSheetError, match="animal ID column"):
        load_measures(p)


def test_measures_vk_sheet_loads():
    from pathlib import Path
    sheet = Path(__file__).resolve().parents[2] / "data" / "vk_behavior_combined.csv"
    if not sheet.exists():
        pytest.skip("VK sheet not in this checkout")
    df = load_measures(sheet)
    assert len(df) == 105 and df["animal_id"].nunique() == 36
    assert "treatment" in df.attrs["skipped_columns"]
