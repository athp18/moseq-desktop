import sys
from pathlib import Path

import pandas as pd
import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.integrate import router  # noqa: E402
from integrate import SampleSheetError, load_sample_sheet, usage_by_animal  # noqa: E402
from integrate.samples import guess_timepoint, sheet_from_index  # noqa: E402


def _entry(uuid, session, subject, folder="s", group="default"):
    return {"uuid": uuid, "group": group,
            "path": [f"/data/{folder}/proc/results_00.h5", f"/data/{folder}/proc/results_00.yaml"],
            "metadata": {"SessionName": session, "SubjectName": subject}}


@pytest.mark.parametrize("text,expected", [
    ("VK_BSL_1234", "BSL"), ("baseline-run", "BSL"), ("vk 7dpi", "7DPI"),
    ("VK_30DPI", "30DPI"), ("day_07_DPI", "7DPI"), ("session1", None), ("bslx", None),
])
def test_guess_timepoint(text, expected):
    assert guess_timepoint(text) == expected


def test_sheet_from_index_uses_names_tags_and_folders():
    index = {"files": [
        _entry("u1", "VK_1001_7DPI", "1001", group="CS"),
        _entry("u2", "VK_1001_a", "1001", folder="30dpi_1001"),
        _entry("u3", "VK_1002_b", "1002"),
    ]}
    df = sheet_from_index(index)
    assert list(df.columns) == ["session", "animal_id", "timepoint", "group"]
    rows = df.set_index("session")
    assert rows.loc["VK_1001_7DPI", "timepoint"] == "7DPI"
    assert rows.loc["VK_1001_7DPI", "group"] == "CS"
    assert rows.loc["VK_1001_a", "timepoint"] == "30DPI"
    assert pd.isna(rows.loc["VK_1002_b", "timepoint"])
    assert rows.loc["VK_1002_b", "animal_id"] == "1002"


def test_sheet_from_index_reports_missing_tags():
    index = {"files": [_entry("u1", "a", ""), _entry("u2", "b", "1002")]}
    with pytest.raises(SampleSheetError) as e:
        sheet_from_index(index)
    assert len(e.value.problems) == 1


def test_repeated_session_names_fall_back_to_uuid():
    # SessionName holds the timepoint, SubjectName the ear tag
    index = {"files": [_entry("u1", "7DPI", "1001"), _entry("u2", "7DPI", "1002"),
                       _entry("u3", "BSL", "1001")]}
    df = sheet_from_index(index)
    assert list(df.columns) == ["session", "session_name", "animal_id", "timepoint", "group"]
    assert df["session"].tolist() == ["u3", "u1", "u2"]
    assert df["timepoint"].tolist() == ["BSL", "7DPI", "7DPI"]


def test_endpoint_writes_loadable_sheet(tmp_path):
    (tmp_path / "moseq2-index.yaml").write_text(yaml.safe_dump({"files": [
        _entry("u1", "VK_1001_BSL", "1001"), _entry("u2", "VK_1002_x", "1002")]}))
    app = FastAPI()
    app.include_router(router, prefix="/integrate")
    client = TestClient(app)

    res = client.post("/integrate/samples/from_index", json={"base_dir": str(tmp_path)})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["n_sessions"] == 2 and body["missing_timepoints"] == 1
    sheet = load_sample_sheet(body["path"])
    assert sheet["animal_id"].tolist() == ["1001", "1002"]

    status = client.get("/integrate/status", params={"base_dir": str(tmp_path)}).json()
    assert status["samples"]["path"] == body["path"]


def test_endpoint_without_index(tmp_path):
    app = FastAPI()
    app.include_router(router, prefix="/integrate")
    res = TestClient(app).post("/integrate/samples/from_index", json={"base_dir": str(tmp_path)})
    assert res.status_code == 404


def test_empty_timepoint_column_is_ignored():
    usage = pd.DataFrame({1: [0.2, 0.4], 2: [0.8, 0.6]}, index=["s1", "s2"])
    sheet = pd.DataFrame({"session": ["s1", "s2"], "animal_id": ["a", "b"], "timepoint": [pd.NA, pd.NA]})
    per_animal, missing = usage_by_animal(usage, sheet)
    assert list(per_animal.index) == ["a", "b"] and missing == []
