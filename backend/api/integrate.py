"""
Integration endpoints: sample sheet and measures management, correlation results.
The correlation itself runs as the 'correlate' pipeline step.
"""

import json
import math
import re
from pathlib import Path

import pandas as pd
import yaml  # PyYAML
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from integrate import SampleSheetError, load_measures, load_sample_sheet
from integrate.samples import measure_columns, sheet_from_index
from pipeline.correlate import integrate_dir, measures_dir

router = APIRouter()


class LoadTableRequest(BaseModel):
    base_dir: str
    source_path: str


class FromIndexRequest(BaseModel):
    base_dir: str


class RemoveMeasuresRequest(BaseModel):
    base_dir: str
    name: str


def _invalid(e: SampleSheetError) -> HTTPException:
    return HTTPException(status_code=422, detail={"problems": e.problems})


def _clean(v):
    """JSON-safe cell value (NaN/NA -> None, numpy scalars -> Python)."""
    if v is None or v is pd.NA:
        return None
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, float) and math.isnan(v):
        return None
    return v


def _sheet_summary(df: pd.DataFrame) -> dict:
    return {
        "n_sessions": int(len(df)),
        "n_animals": int(df["animal_id"].nunique()),
        "timepoints": sorted(df["timepoint"].dropna().unique().tolist()) if "timepoint" in df.columns else [],
        "columns": list(df.columns),
        "preview": [[_clean(v) for v in row] for row in df.head(10).itertuples(index=False)],
    }


def _measures_summary(name: str, df: pd.DataFrame) -> dict:
    return {
        "name": name,
        "n_rows": int(len(df)),
        "n_animals": int(df["animal_id"].nunique()),
        "has_timepoint": "timepoint" in df.columns,
        "measures": measure_columns(df),
        "id_column": df.attrs.get("id_column", "animal_id"),
        "skipped_columns": df.attrs.get("skipped_columns", []),
    }


def _safe_name(stem: str) -> str:
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_")
    return name or "measures"


@router.get("/status")
def integrate_status(base_dir: str):
    base = Path(base_dir)
    idir = integrate_dir(base_dir)

    samples = None
    sheet_path = idir / "samples.csv"
    if sheet_path.exists():
        try:
            samples = _sheet_summary(load_sample_sheet(sheet_path))
            samples["path"] = str(sheet_path)
        except SampleSheetError:
            samples = None

    measures = []
    for mf in sorted(measures_dir(base_dir).glob("*.csv")):
        try:
            measures.append(_measures_summary(mf.stem, load_measures(mf)))
        except SampleSheetError:
            continue

    return {
        "analysis_ready": (base / "_analysis" / "stats_df.parquet").exists(),
        "samples": samples,
        "measures": measures,
        "results": (idir / "correlations.parquet").exists(),
    }


@router.post("/samples")
def load_samples(req: LoadTableRequest):
    try:
        df = load_sample_sheet(req.source_path)
    except SampleSheetError as e:
        raise _invalid(e)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not read file: {e}")

    idir = integrate_dir(req.base_dir)
    idir.mkdir(exist_ok=True)
    df.to_csv(idir / "samples.csv", index=False)
    _clear_results(req.base_dir)
    return _sheet_summary(df)


@router.post("/samples/from_index")
def samples_from_index(req: FromIndexRequest):
    """Write a sample sheet from moseq2-index.yaml: session, ear tag, guessed timepoint."""
    index_path = Path(req.base_dir) / "moseq2-index.yaml"
    if not index_path.exists():
        raise HTTPException(
            status_code=404,
            detail="No moseq2-index.yaml yet. Run the Aggregate step first.",
        )
    try:
        with open(index_path) as f:
            index = yaml.safe_load(f) or {}
        df = sheet_from_index(index)
    except SampleSheetError as e:
        raise _invalid(e)

    idir = integrate_dir(req.base_dir)
    idir.mkdir(exist_ok=True)
    sheet_path = idir / "samples.csv"
    df.to_csv(sheet_path, index=False)
    _clear_results(req.base_dir)
    summary = _sheet_summary(df)
    summary["path"] = str(sheet_path)
    summary["missing_timepoints"] = int(df["timepoint"].isna().sum())
    return summary


@router.post("/measures")
def add_measures(req: LoadTableRequest):
    try:
        df = load_measures(req.source_path)
    except SampleSheetError as e:
        raise _invalid(e)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not read file: {e}")

    mdir = measures_dir(req.base_dir)
    mdir.mkdir(parents=True, exist_ok=True)
    name = _safe_name(Path(req.source_path).stem)
    df.to_csv(mdir / f"{name}.csv", index=False)
    _clear_results(req.base_dir)
    return _measures_summary(name, df)


@router.post("/measures/remove")
def remove_measures(req: RemoveMeasuresRequest):
    path = measures_dir(req.base_dir) / f"{_safe_name(req.name)}.csv"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"No measures table named '{req.name}'")
    path.unlink()
    _clear_results(req.base_dir)
    return {"ok": True}


def _clear_results(base_dir: str) -> None:
    """Inputs changed, so earlier results no longer describe them."""
    idir = integrate_dir(base_dir)
    for name in ("correlations.parquet", "correlations.json"):
        (idir / name).unlink(missing_ok=True)


@router.get("/results")
def correlation_results(base_dir: str):
    idir = integrate_dir(base_dir)
    res_path = idir / "correlations.parquet"
    if not res_path.exists():
        raise HTTPException(status_code=404, detail="No correlation results yet. Run the correlation first.")

    df = pd.read_parquet(res_path)
    summary_path = idir / "correlations.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}

    features = summary.get("features") or sorted(df["feature"].unique().tolist())
    # Measure columns, labelled "source / measure" when several tables are loaded
    pairs = list(dict.fromkeys(zip(df["source"], df["measure"])))
    multi = len({s for s, _ in pairs}) > 1
    labels = [f"{s} / {m}" if multi else m for s, m in pairs]

    def matrix(col: str) -> list:
        lookup = {(r.source, r.measure, int(r.feature)): getattr(r, col) for r in df.itertuples()}
        return [[_clean(lookup.get((s, m, f))) for (s, m) in pairs] for f in features]

    return {
        **summary,
        "features": [int(f) for f in features],
        "measures": labels,
        "r": matrix("r"),
        "q": matrix("q"),
        "n": matrix("n"),
    }
