import sys
import types

import joblib
import numpy as np
import pytest

from pipeline import model


class _P:
    def __init__(self, name, default):
        self.name, self.default = name, default


@pytest.fixture(autouse=True)
def fake_moseq2_model(monkeypatch):
    cli = types.ModuleType("moseq2_model.cli")
    cli.learn_model = types.SimpleNamespace(params=[
        _P("input_file", None), _P("dest_file", None),
        _P("alpha", 5.7), _P("nlags", 3), _P("whiten", "all"), _P("e_step", False),
        _P("max_states", 100), _P("kappa", None), _P("index", ""),
    ])
    monkeypatch.setitem(sys.modules, "moseq2_model", types.ModuleType("moseq2_model"))
    monkeypatch.setitem(sys.modules, "moseq2_model.cli", cli)


def test_cfg_has_every_learn_model_option(tmp_path):
    cfg = model._base_model_cfg({"num_syllables": 50, "alpha": 4.0}, 1000, 10,
                                str(tmp_path / "missing.yaml"))
    for key in ("alpha", "nlags", "whiten", "e_step"):
        assert key in cfg
    assert "input_file" not in cfg
    assert cfg["alpha"] == 4.0
    assert cfg["max_states"] == 50
    assert cfg["kappa"] == 1000 and cfg["num_iter"] == 10
    assert cfg["index"] == ""


def test_reads_moseq_model_file(tmp_path):
    path = str(tmp_path / "m.p")
    joblib.dump({"loglikes": list(range(20)),
                 "labels": [np.array([-5, -5, -5, 1, 1, 1, 2, 2, 2])]}, path, compress=0)
    assert model._median_loglik(path) == pytest.approx(14.5)
    assert model._mean_duration(path, fps=3) == pytest.approx(1.0)
