import yaml
from fastapi.testclient import TestClient

import main

client = TestClient(main.app)


def _index(tmp_path):
    index = {"files": [
        {"uuid": "u1", "group": "default", "path": ["a.h5", "a.yaml"],
         "metadata": {"SessionName": "s_a_bsl", "SubjectName": "29141"}},
        {"uuid": "u2", "group": "default", "path": ["b.h5", "b.yaml"],
         "metadata": {"SessionName": "s_b_bsl", "SubjectName": "29142"}},
        {"uuid": "u3", "group": "default", "path": ["c.h5", "c.yaml"],
         "metadata": {"SessionName": "s_c_bsl", "SubjectName": "99999"}},
    ], "pca_path": ""}
    (tmp_path / "moseq2-index.yaml").write_text(yaml.safe_dump(index))


def test_list_and_save_groups_into_index(tmp_path):
    _index(tmp_path)
    rows = client.get("/sessions/list", params={"base_dir": str(tmp_path)}).json()
    assert [r["subject_name"] for r in rows] == ["29141", "29142", "99999"]

    r = client.post("/sessions/groups", json={"base_dir": str(tmp_path),
                                              "assignments": {"u1": "CS", "u2": "WMS"}})
    assert r.status_code == 200
    saved = yaml.safe_load((tmp_path / "moseq2-index.yaml").read_text())
    assert [f["group"] for f in saved["files"]] == ["CS", "WMS", "default"]
    assert saved["pca_path"] == ""


def test_staged_groups_before_aggregation(tmp_path):
    r = client.post("/sessions/groups", json={"base_dir": str(tmp_path),
                                              "assignments": {"s1": "Control"}})
    assert r.status_code == 200
    assert yaml.safe_load((tmp_path / "group_assignments.yaml").read_text()) == {"s1": "Control"}


def test_from_table_matches_by_ear_tag(tmp_path):
    _index(tmp_path)
    sheet = tmp_path / "behavior.csv"
    sheet.write_text(
        "mouse_id,ear_tag,treatment,timepoint\n"
        "VK_a,29141,CS,BSL\nVK_a,29141,CS,7DPI\nVK_b,29142,WMS,BSL\n"
    )
    r = client.post("/sessions/groups/from_table",
                    json={"base_dir": str(tmp_path), "source_path": str(sheet)})
    body = r.json()
    assert r.status_code == 200, body
    assert body["key_column"] == "ear_tag"
    assert body["group_column"] == "treatment"
    assert body["assignments"] == {"u1": "CS", "u2": "WMS"}
    assert body["unmatched"] == ["s_c_bsl"]


def test_from_table_reports_conflicts_and_other_columns(tmp_path):
    _index(tmp_path)
    sheet = tmp_path / "s.csv"
    sheet.write_text("subject,cohort\n29141,A\n29141,B\n29142,A\n")
    r = client.post("/sessions/groups/from_table",
                    json={"base_dir": str(tmp_path), "source_path": str(sheet),
                          "group_column": "cohort"})
    body = r.json()
    assert body["assignments"] == {"u2": "A"}
    assert body["conflicts"] == ["29141: A, B"]


def test_from_table_needs_an_id_column(tmp_path):
    _index(tmp_path)
    sheet = tmp_path / "s.csv"
    sheet.write_text("foo,treatment\n1,CS\n")
    r = client.post("/sessions/groups/from_table",
                    json={"base_dir": str(tmp_path), "source_path": str(sheet)})
    assert r.status_code == 400
