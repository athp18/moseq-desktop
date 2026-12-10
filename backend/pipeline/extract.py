"""
Extraction runner.
Calls moseq2_extract.helpers.wrappers.extract_wrapper directly,
bypassing the CLI. Iterates over all unextracted sessions in base_dir.
"""

import asyncio
from pathlib import Path
from typing import Optional

from pipeline.capture import capture_to_queue
from pipeline.scanner import read_config, scan


DEPTH_EXTENSIONS = (".dat", ".avi", ".mkv", ".tar.gz")

# Lab defaults, applied before project config.yaml, UI and per-session settings.
EXTRACT_DEFAULTS = {
    "crop_size": [120, 120],
    "bg_roi_depth_range": [550, 650],
}


def _find_depth_file(session_dir: Path) -> Optional[Path]:
    for ext in DEPTH_EXTENSIONS:
        candidates = sorted(session_dir.glob(f"*{ext}"))
        # Prefer files named like depth.*, and never pick the IR stream.
        depth = [c for c in candidates if "depth" in c.name.lower()]
        others = [c for c in candidates if not c.name.lower().startswith("ir")]
        if depth or others:
            return (depth or others)[0]
    return None


def _moseq_defaults() -> dict:
    """Every optional extract parameter with MoSeq's own default, as its GUI does."""
    from moseq2_extract.cli import extract
    return {p.name: p.default for p in extract.params if not p.required}


def _normalize(cfg: dict) -> dict:
    """The UI stores crop size as one number; MoSeq wants a (height, width) pair."""
    cfg = dict(cfg)
    crop = cfg.get("crop_size")
    if isinstance(crop, (int, float)):
        cfg["crop_size"] = [int(crop), int(crop)]
    for key in ("crop_size", "bg_roi_depth_range"):
        if isinstance(cfg.get(key), tuple):
            cfg[key] = list(cfg[key])
    return cfg


def _do_extract(base_dir: str, config: dict, queue: asyncio.Queue) -> None:
    from moseq2_extract.helpers.wrappers import extract_wrapper
    from moseq2_extract.util import read_yaml

    base = Path(base_dir)

    # Merge file config with any overrides passed from the UI
    file_config = read_config(base_dir)
    merged = {**_moseq_defaults(), **EXTRACT_DEFAULTS, **file_config, **config}

    # Load per-session config if present
    session_config_path = base / "session_config.yaml"
    session_configs: dict = {}
    if session_config_path.exists():
        session_configs = read_yaml(str(session_config_path)) or {}

    state = scan(base_dir)
    sessions_to_run = [s for s in state["sessions"] if not s["extracted"] and s["has_depth"]]

    if not sessions_to_run:
        queue.put_nowait({"type": "log", "text": "All sessions already extracted."})
        queue.put_nowait({"type": "done", "success": True})
        return

    queue.put_nowait({"type": "log", "text": f"Extracting {len(sessions_to_run)} session(s)..."})

    with capture_to_queue(queue):
        for session in sessions_to_run:
            session_dir = Path(session["path"])
            depth_file = _find_depth_file(session_dir)
            if depth_file is None:
                queue.put_nowait({"type": "log", "text": f"  Skipping {session['name']}: no depth file found"})
                continue

            # Per-session config overrides global config
            session_cfg = _normalize({**merged, **session_configs.get(session["name"], {})})

            output_dir = str(session_dir / "proc")

            try:
                extract_wrapper(
                    input_file=str(depth_file),
                    output_dir=output_dir,
                    config_data=session_cfg,
                    skip=False,
                )
                # Write sentinel on successful extraction
                (Path(output_dir) / ".done").touch()
                queue.put_nowait({"type": "log", "text": f"  ✓ {session['name']}"})
            except Exception as e:
                queue.put_nowait({"type": "log", "text": f"  ✗ {session['name']}: {e}"})
                queue.put_nowait({"type": "done", "success": False, "detail": str(e)})
                return

    queue.put_nowait({"type": "done", "success": True})


async def run(base_dir: str, config: dict, queue: asyncio.Queue) -> None:
    await asyncio.to_thread(_do_extract, base_dir, config, queue)
