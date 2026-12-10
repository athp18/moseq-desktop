"""End-to-end test: sample sheet + measures -> correlate step -> results endpoint."""

import asyncio
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.integrate import router  # noqa: E402
from pipeline.correlate import _do_correlate  # noqa: E402
from pipeline.scanner import scan  # noqa: E402

N_ANIMALS = 12
N_SYL = 6


@pytest.fixture
def project(tmp_path):
    """A project with Analyze output for 12 animals at two timepoints.

    Syllable 0 usage at 7dpi is planted to track the rotarod score.
    """
    rng = np.random.default_rng(3)
    rotarod = rng.normal(100, 20, N_ANIMALS)
    stats_rows, moseq_rows, sheet_rows = [], [], []
    for a in range(N_ANIMALS):
        for tp in ("bsl", "7dpi"):
            uuid = f"uuid-{a}-{tp}"
            session = f"mouse{a}_{tp}"
            usage = rng.dirichlet(np.ones(N_SYL))
            if tp == "7dpi":
                planted = 0.05 + 0.002 * rotarod[a]
                usage[1:] *= (1 - planted) / usage[1:].sum()
                usage[0] = planted
            for s in range(N_SYL):
                stats_rows.append({"group": "g", "uuid": uuid, "syllable": s, "usage": usage[s]})
            moseq_rows.append({"uuid": uuid, "SessionName": session})
            sheet_rows.append({"session": session, "animal_id": f"M{a}", "timepoint": tp})

    (tmp_path / "_analysis").mkdir()
    pd.DataFrame(stats_rows).to_parquet(tmp_path / "_analysis" / "stats_df.parquet")
    pd.DataFrame(moseq_rows).to_parquet(tmp_path / "_analysis" / "moseq_df.parquet")

    inputs = tmp_path / "inputs"
    inputs.mkdir()
    pd.DataFrame(sheet_rows).to_csv(inputs / "samples.csv", index=False)
    pd.DataFrame({
        "Animal ID": [f"M{a}" for a in range(N_ANIMALS)],
        "rotarod": rotarod,
        "lesion_volume": rng.normal(2, 0.5, N_ANIMALS),
    }).to_csv(inputs / "assays.csv", index=False)
    return tmp_path


def _run(base: Path, config: dict) -> dict:
    q: asyncio.Queue = asyncio.Queue()
    _do_correlate(str(base), config, q)
    msgs = []
    while not q.empty():
        msgs.append(q.get_nowait())
    return msgs[-1]


def test_full_flow(project):
    app = FastAPI()
    app.include_router(router, prefix="/integrate")
    client = TestClient(app)
    base = str(project)

    status = client.get("/integrate/status", params={"base_dir": base}).json()
    assert status == {"analysis_ready": True, "samples": None, "measures": [], "results": False}

    r = client.post("/integrate/samples", json={"base_dir": base, "source_path": str(project / "inputs/samples.csv")})
    assert r.status_code == 200
    assert r.json()["n_animals"] == N_ANIMALS
    assert r.json()["timepoints"] == ["7dpi", "bsl"]

    r = client.post("/integrate/measures", json={"base_dir": base, "source_path": str(project / "inputs/assays.csv")})
    assert r.status_code == 200
    assert r.json()["measures"] == ["rotarod", "lesion_volume"]

    # Without a timepoint the match is ambiguous
    done = _run(project, {})
    assert not done["success"] and "Pick which timepoint" in done["detail"]

    done = _run(project, {"timepoint": "7dpi", "n_syllables": 6})
    assert done["success"], done
    assert scan(base)["correlated"]

    res = client.get("/integrate/results", params={"base_dir": base}).json()
    assert res["measures"] == ["rotarod", "lesion_volume"]
    assert len(res["r"]) == 6 and len(res["r"][0]) == 2
    row0 = res["features"].index(0)
    assert res["r"][row0][0] > 0.8 and res["q"][row0][0] < 0.05

    # Replacing inputs clears stale results
    client.post("/integrate/measures/remove", json={"base_dir": base, "name": "assays"})
    assert client.get("/integrate/status", params={"base_dir": base}).json()["results"] is False


def test_invalid_sheet_returns_problems(project, tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("session,group\ns1,a\n")
    app = FastAPI()
    app.include_router(router, prefix="/integrate")
    r = TestClient(app).post("/integrate/samples", json={"base_dir": str(project), "source_path": str(bad)})
    assert r.status_code == 422
    assert any("animal_id" in p for p in r.json()["detail"]["problems"])
