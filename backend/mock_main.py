"""
Mock backend — no moseq2 required.
Returns realistic sample data for every endpoint so the frontend
can be developed and previewed independently.

Run with:
    python3 backend/mock_main.py
Then in another terminal:
    npm run dev
"""

import asyncio
import base64
import io
import math
import time
import argparse

import numpy as np
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="MoSeq Desktop — Mock Backend")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# ── Helpers ──────────────────────────────────────────────────────────────────

def _fake_base64_png(width=512, height=424, with_roi=True) -> str:
    """Generate a synthetic depth-like grayscale frame with a circular ROI overlay."""
    from PIL import Image, ImageDraw

    # Simulate a depth image: gradient background with bucket floor
    frame = np.zeros((height, width), dtype=np.uint8)
    cx, cy = width // 2, height // 2
    for y in range(height):
        for x in range(width):
            d = math.sqrt((x - cx) ** 2 + (y - cy) ** 2)
            frame[y, x] = int(max(0, min(255, 180 - d * 0.25)))

    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    rgba[:, :, 0] = frame
    rgba[:, :, 1] = frame
    rgba[:, :, 2] = frame
    rgba[:, :, 3] = 255

    if with_roi:
        roi_r = min(width, height) // 2 - 40
        for y in range(height):
            for x in range(width):
                if math.sqrt((x - cx) ** 2 + (y - cy) ** 2) < roi_r:
                    rgba[y, x, 0] = int(frame[y, x] * 0.6)
                    rgba[y, x, 1] = min(255, int(frame[y, x] * 0.6) + 120)
                    rgba[y, x, 2] = int(frame[y, x] * 0.6)

    img = Image.fromarray(rgba, "RGBA")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def _scree_data(n=10):
    """Realistic exponentially decaying explained variance."""
    raw = np.array([math.exp(-0.5 * i) for i in range(n)], dtype=float)
    raw /= raw.sum()
    cumulative = np.cumsum(raw).tolist()
    return {
        "explained_variance_ratio": raw.tolist(),
        "explained_variance": (raw * 1000).tolist(),
        "cumulative_variance_ratio": cumulative,
        "n_components": n,
    }


MOCK_SESSIONS = [
    {"uuid": "uuid-001", "name": "session_saline_01",   "subject": "mouse_01", "group": "saline",      "extracted": True},
    {"uuid": "uuid-002", "name": "session_saline_02",   "subject": "mouse_02", "group": "saline",      "extracted": True},
    {"uuid": "uuid-003", "name": "session_saline_03",   "subject": "mouse_03", "group": "saline",      "extracted": True},
    {"uuid": "uuid-004", "name": "session_amphet_01",   "subject": "mouse_04", "group": "amphetamine", "extracted": True},
    {"uuid": "uuid-005", "name": "session_amphet_02",   "subject": "mouse_05", "group": "amphetamine", "extracted": True},
    {"uuid": "uuid-006", "name": "session_amphet_03",   "subject": "mouse_06", "group": "amphetamine", "extracted": False},
]

MOCK_SCAN_RESULTS = {
    "kappas":                [10000, 31623, 100000, 316228, 1000000, 3162278, 10000000],
    "median_loglikelihoods": [-2.18, -1.94, -1.72,  -1.54,   -1.63,   -1.81,    -2.03],
    "mean_durations":        [ 0.18,  0.27,  0.41,   0.54,    0.70,    0.91,     1.18],
    "model_paths":           [f"/mock/project/_model/scan/model_kappa{k}.p"
                              for k in [10000, 31623, 100000, 316228, 1000000, 3162278, 10000000]],
    "best_kappa_idx":        3,
    "best_kappa":            316228,
    "changepoint_duration":  0.52,
}

MOCK_LOGS = {
    "extract": [
        "Scanning base directory...",
        "Found 6 session(s) to extract.",
        "Processing: session_saline_01/depth.dat",
        "Getting background...",
        "Automatically setting depth range.",
        "Getting roi...",
        "Detected true depth: 693.0",
        "Extracting frames [########--------] 50%",
        "Extracting frames [################] 100%",
        "  ✓ session_saline_01",
        "Processing: session_saline_02/depth.dat",
        "Getting background...",
        "Getting roi...",
        "Detected true depth: 701.0",
        "Extracting frames [################] 100%",
        "  ✓ session_saline_02",
        "All sessions extracted successfully.",
    ],
    "aggregate": [
        "Aggregating extraction results...",
        "Found 5 completed extraction(s).",
        "Copying session_saline_01_results_00.h5...",
        "Copying session_saline_02_results_00.h5...",
        "Copying session_saline_03_results_00.h5...",
        "Copying session_amphet_01_results_00.h5...",
        "Copying session_amphet_02_results_00.h5...",
        "Results successfully aggregated in aggregate_results/",
        "Number of sessions included in index file: 5",
        "Index file path: moseq2-index.yaml",
        "Applied 5 staged group assignment(s) to index.",
    ],
    "pca": [
        "Loading extraction data...",
        "Found 5 session(s)",
        "Access dask dashboard at http://localhost:8787",
        "Dataset size: 1.24GB",
        "Setting number of workers to: 4",
        "Overriding memory per worker to 3.2GB",
        "Training PCA (rank=10)...",
        "[########--------] training SVD  50%",
        "[################] training SVD 100%",
        "PCA training complete.",
        "Applying PCA to 5 session(s)...",
        "Computing scores: 100%|██████████| 5/5",
        "  [uuid-001] shape=(18432, 10), NaN frames=0.2%",
        "  [uuid-002] shape=(17901, 10), NaN frames=0.1%",
        "  [uuid-003] shape=(18100, 10), NaN frames=0.3%",
        "  [uuid-004] shape=(17650, 10), NaN frames=0.1%",
        "  [uuid-005] shape=(18200, 10), NaN frames=0.4%",
        "PCA scores complete.",
        "Computing changepoints...",
        "Changepoints complete.",
    ],
    "model": [
        "Training AR-HMM (K=100, 100 iterations)...",
        "Training ARHMM:   0%|          | 0/100",
        "Training ARHMM:  50%|█████     | 50/100",
        "Training ARHMM: 100%|██████████| 100/100",
        "Model saved: _model/model_k100.p",
    ],
    "model-scan": [
        "Kappa scan: 7 models, range [1e+04, 1e+07], 100 iters each",
        "",
        "[1/7] kappa=10,000",
        "Training ARHMM:   0%|          | 0/100",
        "Training ARHMM: 100%|██████████| 100/100",
        "  median log-lik=-2.1800  mean_dur=0.180s",
        "",
        "[2/7] kappa=31,623",
        "Training ARHMM:   0%|          | 0/100",
        "Training ARHMM: 100%|██████████| 100/100",
        "  median log-lik=-1.9400  mean_dur=0.270s",
        "",
        "[3/7] kappa=100,000",
        "Training ARHMM:   0%|          | 0/100",
        "Training ARHMM: 100%|██████████| 100/100",
        "  median log-lik=-1.7200  mean_dur=0.410s",
        "",
        "[4/7] kappa=316,228",
        "Training ARHMM:   0%|          | 0/100",
        "Training ARHMM: 100%|██████████| 100/100",
        "  median log-lik=-1.5400  mean_dur=0.540s",
        "",
        "[5/7] kappa=1,000,000",
        "Training ARHMM:   0%|          | 0/100",
        "Training ARHMM: 100%|██████████| 100/100",
        "  median log-lik=-1.6300  mean_dur=0.700s",
        "",
        "[6/7] kappa=3,162,278",
        "Training ARHMM:   0%|          | 0/100",
        "Training ARHMM: 100%|██████████| 100/100",
        "  median log-lik=-1.8100  mean_dur=0.910s",
        "",
        "[7/7] kappa=10,000,000",
        "Training ARHMM:   0%|          | 0/100",
        "Training ARHMM: 100%|██████████| 100/100",
        "  median log-lik=-2.0300  mean_dur=1.180s",
        "",
        "Scan complete. Best kappa = 316,228",
    ],
    "model-final": [
        "Training final AR-HMM  kappa=316228  K=100  1000 iterations",
        "Output: _model/model_kappa316228_final.p",
        "Entering modeling training",
        "Training ARHMM:   0%|          | 0/1000",
        "Training ARHMM:  10%|█         | 100/1000",
        "Training ARHMM:  20%|██        | 200/1000",
        "Training ARHMM:  30%|███       | 300/1000",
        "Training ARHMM:  40%|████      | 400/1000",
        "Training ARHMM:  50%|█████     | 500/1000",
        "Training ARHMM:  60%|██████    | 600/1000",
        "Training ARHMM:  70%|███████   | 700/1000",
        "Training ARHMM:  80%|████████  | 800/1000",
        "Training ARHMM:  90%|█████████ | 900/1000",
        "Training ARHMM: 100%|██████████| 1000/1000",
        "Final model saved: _model/model_kappa316228_final.p",
    ],
    "analyze": [
        "Analysis step coming soon.",
    ],
    "correlate": [
        "Sample sheet: 36 sessions, 12 animals",
        "Syllable usage: 36 sessions x 38 syllables",
        "Using timepoint: 7dpi",
        "Features: top 20 syllables by mean usage",
        "Method: spearman, FDR within each measure, minimum n = 5",
        "  behavior_assays: 12 matched animals x 6 measures",
        "  lesion_volume: 12 matched animals x 1 measures",
        "11 of 140 syllable-measure pairs significant at q < 0.05",
        "Correlation complete.",
    ],
}


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok", "mock": True}


# Project
@app.post("/project/open")
def open_project(req: dict):
    return {
        "state": {
            "base_dir": req.get("path", "/mock/project"),
            "sessions": [
                {
                    "name": s["name"],
                    "path": f"/mock/project/{s['name']}",
                    "has_depth": True,
                    "extracted": s["extracted"],
                    "extraction_path": f"/mock/project/{s['name']}/proc" if s["extracted"] else None,
                }
                for s in MOCK_SESSIONS
            ],
            "aggregated": True,
            "pca_trained": True,
            "pca_applied": True,
            "changepoints_computed": True,
            "model_trained": True,
            "model_applied": True,
            "selected_model": "/mock/project/_model/model_kappa316228_final.p",
            "correlated": _MOCK_INTEGRATE["results"],
        },
        "config": {
            "pca_components": 10,
            "npcs": 7,
            "num_syllables": 100,
            "num_iter": 100,
            "fps": 30,
            "min_height": 10,
            "max_height": 100,
        }
    }


@app.get("/project/scan")
def scan_project(path: str):
    return open_project({"path": path})["state"]


@app.get("/project/sessions")
def get_sessions(path: str):
    return [
        {
            "name": s["name"],
            "path": f"{path}/{s['name']}",
            "has_depth": True,
            "extracted": s["extracted"],
            "extraction_path": f"{path}/{s['name']}/proc" if s["extracted"] else None,
            "metadata": {"SessionName": s["name"], "SubjectName": s["subject"]},
        }
        for s in MOCK_SESSIONS
    ]


@app.post("/project/config")
def update_config(req: dict):
    return {"ok": True}


# Sessions / groups
_MOCK_GROUPS = {s["uuid"]: s["group"] for s in MOCK_SESSIONS}


@app.get("/sessions/list")
def list_sessions(base_dir: str):
    return [
        {
            "uuid": s["uuid"],
            "session_name": s["name"],
            "subject_name": s["subject"],
            "group": _MOCK_GROUPS[s["uuid"]],
            "has_index": True,
        }
        for s in MOCK_SESSIONS
    ]


@app.post("/sessions/groups")
def update_groups(req: dict):
    _MOCK_GROUPS.update(req.get("assignments", {}))
    return {"ok": True}


@app.get("/sessions/groups/unique")
def unique_groups(base_dir: str):
    return list(dict.fromkeys(_MOCK_GROUPS.values()))


@app.post("/sessions/groups/from_table")
def groups_from_table(req: dict):
    col = req.get("group_column") or "treatment"
    labels = {"treatment": ["Control", "CS", "WMS"], "cohort": ["A", "B", "A"]}.get(col, ["x", "y", "z"])
    assignments = {s["uuid"]: labels[i % 3] for i, s in enumerate(MOCK_SESSIONS[:-1])}
    return {
        "key_column": "ear_tag",
        "match_on": "subject_name",
        "columns": ["mouse_id", "treatment", "cohort", "timepoint"],
        "group_column": col,
        "assignments": assignments,
        "unmatched": [MOCK_SESSIONS[-1]["name"]],
        "conflicts": [],
    }


# ROI
@app.post("/roi/preview")
def roi_preview(req: dict):
    return {
        "composite": _fake_base64_png(with_roi=True),
        "frame": _fake_base64_png(with_roi=False),
        "shape": [424, 512],
        "detected_depth_range": [650, 750],
    }


@app.post("/roi/save")
def roi_save(req: dict):
    return {"ok": True}


@app.get("/roi/session_config")
def get_session_config(base_dir: str):
    return {
        "session_saline_01": {"bg_roi_depth_range": [650, 750]},
        "session_amphet_01": {"bg_roi_depth_range": [660, 760]},
    }


# Analysis
@app.get("/analyze/status")
def analyze_status(base_dir: str):
    return {
        "moseq_df": True,
        "stats_df": True,
        "groups": ["saline", "amphetamine"],
    }


@app.get("/analyze/syllable_usage")
def syllable_usage(base_dir: str, n_syllables: int = 20):
    import random
    rng = random.Random(42)
    syls = list(range(n_syllables))
    saline_base    = [max(0.001, 0.08 * math.exp(-0.12 * i) + rng.gauss(0, 0.005)) for i in syls]
    amphet_base    = [max(0.001, 0.07 * math.exp(-0.10 * i) + rng.gauss(0, 0.005)) for i in syls]
    def _normalize(v):
        s = sum(v); return [x / s for x in v]
    return {
        "syllables": syls,
        "groups": {
            "saline":      _normalize(saline_base),
            "amphetamine": _normalize(amphet_base),
        },
    }


@app.get("/analyze/scalars")
def scalar_summary(base_dir: str):
    return {
        "scalars": ["velocity_2d_mm", "height_ave_mm", "width_mm", "length_mm", "area_mm"],
        "groups": {
            "saline": {
                "velocity_2d_mm": {"mean": 44.2,  "sem": 2.1},
                "height_ave_mm":  {"mean": 28.3,  "sem": 0.9},
                "width_mm":       {"mean": 55.1,  "sem": 1.4},
                "length_mm":      {"mean": 82.4,  "sem": 2.3},
                "area_mm":        {"mean": 3420.0, "sem": 95.0},
            },
            "amphetamine": {
                "velocity_2d_mm": {"mean": 63.8,  "sem": 3.4},
                "height_ave_mm":  {"mean": 29.1,  "sem": 1.1},
                "width_mm":       {"mean": 53.7,  "sem": 1.6},
                "length_mm":      {"mean": 80.9,  "sem": 2.8},
                "area_mm":        {"mean": 3380.0, "sem": 102.0},
            },
        },
    }


@app.get("/analyze/transitions")
def transition_matrix(base_dir: str, n_syllables: int = 20):
    import random
    rng = random.Random(7)
    def _rand_trans(n):
        mat = [[max(0, rng.gauss(0.03, 0.025)) for _ in range(n)] for _ in range(n)]
        for i in range(n):
            s = sum(mat[i]) or 1
            mat[i] = [v / s for v in mat[i]]
        return mat
    return {
        "n_syllables": n_syllables,
        "groups": {
            "saline":      _rand_trans(n_syllables),
            "amphetamine": _rand_trans(n_syllables),
        },
    }


# Integration (sample sheet, measures, correlation)
_MOCK_INTEGRATE = {"samples": False, "measures": [], "results": False}

_MOCK_SHEET = {
    "n_sessions": 36,
    "n_animals": 12,
    "timepoints": ["30dpi", "7dpi", "bsl"],
    "columns": ["session", "animal_id", "timepoint", "group", "sex", "age"],
    "preview": [
        [f"C3{a:02d}M{m}_{tp}", f"C3{a:02d}M{m}", tp, g, "M", "aged"]
        for (a, m, g) in [(4, 1, "CS"), (4, 2, "CS"), (5, 1, "WMS"), (5, 2, "WMS")]
        for tp in ("bsl", "7dpi")
    ][:10],
}

_MOCK_MEASURE_TABLES = {
    "behavior_assays": ["rotarod", "wire_hang", "gridwalk_inv", "nor_di", "y_maze", "open_field_inv"],
    "lesion_volume": ["lesion_volume_mm3"],
}


def _mock_measure_summary(name):
    return {"name": name, "n_rows": 12, "n_animals": 12, "has_timepoint": False,
            "measures": _MOCK_MEASURE_TABLES[name]}


@app.get("/integrate/status")
def integrate_status(base_dir: str):
    return {
        "analysis_ready": True,
        "samples": {**_MOCK_SHEET, "path": f"{base_dir}/_integrate/samples.csv"} if _MOCK_INTEGRATE["samples"] else None,
        "measures": [_mock_measure_summary(n) for n in _MOCK_INTEGRATE["measures"]],
        "results": _MOCK_INTEGRATE["results"],
    }


@app.post("/integrate/samples")
def integrate_samples(req: dict):
    _MOCK_INTEGRATE.update(samples=True, results=False)
    return _MOCK_SHEET


@app.post("/integrate/samples/from_index")
def integrate_samples_from_index(req: dict):
    _MOCK_INTEGRATE.update(samples=True, results=False)
    return {**_MOCK_SHEET, "path": f"{req.get('base_dir', '')}/_integrate/samples.csv", "missing_timepoints": 4}


@app.post("/integrate/measures")
def integrate_measures(req: dict):
    remaining = [n for n in _MOCK_MEASURE_TABLES if n not in _MOCK_INTEGRATE["measures"]]
    name = remaining[0] if remaining else "behavior_assays"
    if name not in _MOCK_INTEGRATE["measures"]:
        _MOCK_INTEGRATE["measures"].append(name)
    _MOCK_INTEGRATE["results"] = False
    return _mock_measure_summary(name)


@app.post("/integrate/measures/remove")
def integrate_remove_measures(req: dict):
    if req.get("name") in _MOCK_INTEGRATE["measures"]:
        _MOCK_INTEGRATE["measures"].remove(req["name"])
    _MOCK_INTEGRATE["results"] = False
    return {"ok": True}


@app.get("/integrate/results")
def integrate_results(base_dir: str):
    rng = np.random.default_rng(11)
    features = list(range(20))
    tables = _MOCK_INTEGRATE["measures"] or list(_MOCK_MEASURE_TABLES)
    multi = len(tables) > 1
    labels = [f"{t} / {m}" if multi else m for t in tables for m in _MOCK_MEASURE_TABLES[t]]
    r = np.clip(rng.normal(0, 0.3, (len(features), len(labels))), -0.95, 0.95)
    # A few strong motor/cognitive associations, like the paper's Fig. 1D
    for f, m, v in [(1, 0, 0.82), (3, 0, 0.74), (1, 2, 0.71), (7, 3, -0.78), (9, 4, -0.69), (12, 5, 0.73), (5, 1, -0.76)]:
        if m < len(labels):
            r[f, m] = v
    q = np.clip(np.exp(-9 * np.abs(r) ** 2) * 0.9, 0.0005, 1.0)
    return {
        "timepoint": "7dpi",
        "method": "spearman",
        "min_n": 5,
        "features": features,
        "sources": [{"name": t, "n_animals": 12, "measures": _MOCK_MEASURE_TABLES[t]} for t in tables],
        "missing_sessions": [],
        "n_tests": int(r.size),
        "n_significant": int((q < 0.05).sum()),
        "measures": labels,
        "r": r.round(3).tolist(),
        "q": q.round(4).tolist(),
        "n": [[12] * len(labels) for _ in features],
    }


# PCA
@app.get("/pca/scree")
def scree(base_dir: str):
    return _scree_data(n=10)


@app.post("/pca/npcs")
def set_npcs(req: dict):
    return {"ok": True, "npcs": req.get("npcs", 10)}


# Model
@app.get("/model/scan/results")
def model_scan_results(base_dir: str):
    return MOCK_SCAN_RESULTS


# Pipeline — run / cancel / status
@app.post("/pipeline/{step}/run")
def run_step(step: str, req: dict):
    return {"ok": True, "step": step}


@app.post("/pipeline/{step}/cancel")
def cancel_step(step: str):
    return {"ok": True}


@app.get("/pipeline/{step}/status")
def step_status(step: str):
    return {"status": "idle"}


# Pipeline — WebSocket log streaming
@app.websocket("/pipeline/{step}/logs")
async def stream_logs(websocket: WebSocket, step: str):
    await websocket.accept()
    lines = MOCK_LOGS.get(step, [f"Running {step}..."])
    try:
        for line in lines:
            await asyncio.sleep(0.25)
            await websocket.send_json({"type": "log", "text": line})
        await asyncio.sleep(0.3)
        if step == "correlate":
            _MOCK_INTEGRATE["results"] = True
        await websocket.send_json({"type": "done", "success": True})
    except WebSocketDisconnect:
        pass


if __name__ == "__main__":
    import uvicorn
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    print(f"Mock backend running on http://localhost:{args.port}")
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
