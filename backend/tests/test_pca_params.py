"""PCA params must match the moseq2_pca 1.5.2 function signatures."""
import sys
import types

import pytest

from pipeline import pca

# clean_frames(frames, medfilter_space, gaussfilter_space, medfilter_time,
#              gaussfilter_time, detrend_time, tailfilter, tail_threshold)
CLEAN_FRAMES_KWARGS = {
    "medfilter_space", "gaussfilter_space", "medfilter_time",
    "gaussfilter_time", "detrend_time", "tailfilter", "tail_threshold",
}
# get_changepoints(scores, k, sigma, peak_height, peak_neighbors, baseline,
#                  timestamps, session); "rps" is popped first.
CHANGEPOINT_KWARGS = {"k", "sigma", "peak_height", "peak_neighbors", "baseline", "rps"}


@pytest.fixture(autouse=True)
def fake_moseq2_pca(monkeypatch):
    util = types.ModuleType("moseq2_pca.util")
    util.select_strel = lambda shape, size: ("strel", shape, size)
    monkeypatch.setitem(sys.modules, "moseq2_pca", types.ModuleType("moseq2_pca"))
    monkeypatch.setitem(sys.modules, "moseq2_pca.util", util)


def test_clean_params_only_uses_clean_frames_kwargs():
    params = pca._clean_params({"tail_filter_size": 9, "tail_filter_shape": "ellipse"})
    assert set(params) <= CLEAN_FRAMES_KWARGS
    assert params["tailfilter"] == ("strel", "ellipse", (9, 9))


def test_clean_params_defaults_match_moseq_cli():
    params = pca._clean_params({})
    assert params["gaussfilter_space"] == (1.5, 1)
    assert params["tailfilter"] == ("strel", "ellipse", (9, 9))


def test_changepoint_params_use_moseq_names():
    params = pca._changepoint_params({})
    assert set(params) <= CHANGEPOINT_KWARGS
    assert params == {"k": 6, "sigma": 3.5, "peak_height": 0.5, "peak_neighbors": 1, "rps": 300}
