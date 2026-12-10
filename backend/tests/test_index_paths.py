import yaml

from pipeline.index_paths import ensure_pca_path


def _write_index(tmp_path, pca_path):
    (tmp_path / "moseq2-index.yaml").write_text(
        yaml.safe_dump({"files": [{"uuid": "u1", "group": "CS"}], "pca_path": pca_path}))


def _read(tmp_path):
    return yaml.safe_load((tmp_path / "moseq2-index.yaml").read_text())


def _scores(tmp_path):
    (tmp_path / "_pca").mkdir()
    (tmp_path / "_pca" / "pca_scores.h5").write_bytes(b"x")


def test_sets_missing_pca_path(tmp_path):
    _write_index(tmp_path, "")
    _scores(tmp_path)
    assert ensure_pca_path(str(tmp_path)) == "_pca/pca_scores.h5"
    index = _read(tmp_path)
    assert index["pca_path"] == "_pca/pca_scores.h5"
    assert index["files"][0]["group"] == "CS"


def test_fixes_stale_path(tmp_path):
    _write_index(tmp_path, "/old/machine/pca_scores.h5")
    _scores(tmp_path)
    assert ensure_pca_path(str(tmp_path)) == "_pca/pca_scores.h5"


def test_keeps_valid_path(tmp_path):
    other = tmp_path / "elsewhere.h5"
    other.write_bytes(b"x")
    _write_index(tmp_path, str(other))
    _scores(tmp_path)
    assert ensure_pca_path(str(tmp_path)) == str(other)


def test_no_scores_no_change(tmp_path):
    _write_index(tmp_path, None)
    assert ensure_pca_path(str(tmp_path)) is None
    assert _read(tmp_path)["pca_path"] is None
