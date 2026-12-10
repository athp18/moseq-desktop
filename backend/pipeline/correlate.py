"""
Correlate step runner.

Links per-session syllable usage (from the Analyze step) to per-animal
measures through the project's sample sheet, using the ``integrate`` package.

Project layout:
    _integrate/samples.csv          sample sheet (session -> animal_id, ...)
    _integrate/measures/<name>.csv  one or more per-animal measure tables
    _integrate/correlations.parquet results (long: source, feature, measure, r, p, q, n)
    _integrate/correlations.json    run settings and summary
"""

import asyncio
import json
from pathlib import Path

import pandas as pd

INTEGRATE_DIR = "_integrate"


def integrate_dir(base_dir: str) -> Path:
    return Path(base_dir) / INTEGRATE_DIR


def measures_dir(base_dir: str) -> Path:
    return integrate_dir(base_dir) / "measures"


def _log(queue: asyncio.Queue, text: str) -> None:
    queue.put_nowait({"type": "log", "text": text})


def _fail(queue: asyncio.Queue, detail: str) -> None:
    queue.put_nowait({"type": "done", "success": False, "detail": detail})


def _session_names(base: Path) -> dict:
    """uuid -> SessionName, read from the analysis moseq_df if available."""
    path = base / "_analysis" / "moseq_df.parquet"
    try:
        df = pd.read_parquet(path, columns=["uuid", "SessionName"])
    except Exception:
        return {}
    df = df.drop_duplicates("uuid")
    return dict(zip(df["uuid"], df["SessionName"]))


def _do_correlate(base_dir: str, config: dict, queue: asyncio.Queue) -> None:
    from integrate import (
        SampleSheetError, align, correlate, load_measures,
        load_sample_sheet, usage_by_animal, usage_by_session,
    )
    from integrate.behavior import top_syllables

    base = Path(base_dir)
    idir = integrate_dir(base_dir)
    stats_path = base / "_analysis" / "stats_df.parquet"
    sheet_path = idir / "samples.csv"
    measure_files = sorted(measures_dir(base_dir).glob("*.csv"))

    if not stats_path.exists():
        return _fail(queue, "No syllable statistics found. Run Compute Analysis in the Analyze step first.")
    if not sheet_path.exists():
        return _fail(queue, "No sample sheet loaded.")
    if not measure_files:
        return _fail(queue, "No measures tables loaded.")

    timepoint = config.get("timepoint") or None
    n_syllables = int(config.get("n_syllables", 20))
    method = config.get("method", "spearman")
    min_n = int(config.get("min_n", 5))

    try:
        sheet = load_sample_sheet(sheet_path)
    except SampleSheetError as e:
        return _fail(queue, f"Sample sheet: {e}")

    _log(queue, f"Sample sheet: {len(sheet)} sessions, {sheet['animal_id'].nunique()} animals")

    stats_df = pd.read_parquet(stats_path)
    # Match on session names unless the sheet uses uuids, or the names repeat
    # (e.g. SessionName holds the timepoint), in which case only uuids are unique.
    names = _session_names(base)
    sheet_sessions = set(sheet["session"])
    uses_uuids = sheet_sessions <= set(stats_df["uuid"].astype(str))
    if uses_uuids or len(set(names.values())) < len(names):
        names = {}
    session_usage = usage_by_session(stats_df, names)
    _log(queue, f"Syllable usage: {session_usage.shape[0]} sessions x {session_usage.shape[1]} syllables")

    try:
        behavior, missing = usage_by_animal(session_usage, sheet, timepoint=timepoint)
    except ValueError as e:
        return _fail(queue, str(e))
    if missing:
        shown = ", ".join(missing[:5]) + (" ..." if len(missing) > 5 else "")
        _log(queue, f"  {len(missing)} sample-sheet session(s) have no modeled data and were skipped: {shown}")
    if timepoint:
        _log(queue, f"Using timepoint: {timepoint}")

    features = top_syllables(behavior, n_syllables)
    behavior = behavior[features]
    _log(queue, f"Features: top {len(features)} syllables by mean usage")
    _log(queue, f"Method: {method}, FDR within each measure, minimum n = {min_n}")

    results = []
    sources = []
    for mf in measure_files:
        name = mf.stem
        try:
            measures = load_measures(mf)
            f, v = align(behavior, measures)
        except (SampleSheetError, ValueError) as e:
            return _fail(queue, f"{name}: {e}")
        _log(queue, f"  {name}: {len(f)} matched animals x {v.shape[1]} measures")
        res = correlate(f, v, method=method, min_n=min_n)
        res.insert(0, "source", name)
        results.append(res)
        sources.append({"name": name, "n_animals": int(len(f)), "measures": list(v.columns)})

    out = pd.concat(results, ignore_index=True)
    out["feature"] = out["feature"].astype(int)
    out.to_parquet(idir / "correlations.parquet", index=False)

    n_sig = int((out["q"] < 0.05).sum())
    summary = {
        "timepoint": timepoint,
        "method": method,
        "min_n": min_n,
        "features": [int(x) for x in features],
        "sources": sources,
        "missing_sessions": missing,
        "n_tests": int(len(out)),
        "n_significant": n_sig,
    }
    (idir / "correlations.json").write_text(json.dumps(summary, indent=2))

    _log(queue, f"{n_sig} of {len(out)} syllable-measure pairs significant at q < 0.05")
    _log(queue, "Correlation complete.")
    queue.put_nowait({"type": "done", "success": True})


async def run(base_dir: str, config: dict, queue: asyncio.Queue) -> None:
    await asyncio.to_thread(_do_correlate, base_dir, config, queue)
