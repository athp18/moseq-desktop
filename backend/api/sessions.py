"""
Session metadata and group assignment endpoints.
Groups live in moseq2-index.yaml under files[*].group.
If the index doesn't exist yet (pre-aggregation), we stage
assignments in group_assignments.yaml and apply them post-aggregation.
"""

from pathlib import Path
from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import yaml  # PyYAML; ruamel removed safe_load/safe_dump

router = APIRouter()


def _load_index(base_dir: str) -> Optional[dict]:
    path = Path(base_dir) / "moseq2-index.yaml"
    if not path.exists():
        return None
    with open(path) as f:
        return yaml.safe_load(f)


def _save_index(base_dir: str, index: dict) -> None:
    path = Path(base_dir) / "moseq2-index.yaml"
    with open(path, "w") as f:
        yaml.safe_dump(index, f, sort_keys=False)


def _load_staged(base_dir: str) -> dict:
    path = Path(base_dir) / "group_assignments.yaml"
    if not path.exists():
        return {}
    with open(path) as f:
        return yaml.safe_load(f) or {}


def _save_staged(base_dir: str, assignments: dict) -> None:
    path = Path(base_dir) / "group_assignments.yaml"
    with open(path, "w") as f:
        yaml.safe_dump(assignments, f, sort_keys=False)


def _session_rows(base_dir: str) -> list[dict]:
    """
    Returns a flat list of session dicts with fields:
      uuid, session_name, subject_name, group, has_index
    Sources: moseq2-index.yaml if present, else scans session dirs.
    """
    index = _load_index(base_dir)
    staged = _load_staged(base_dir)

    if index is not None:
        rows = []
        for entry in index.get("files", []):
            uuid = entry.get("uuid", "")
            meta = entry.get("metadata", {})
            rows.append({
                "uuid": uuid,
                "session_name": meta.get("SessionName", uuid),
                "subject_name": meta.get("SubjectName", ""),
                "group": entry.get("group", staged.get(uuid, "default")),
                "has_index": True,
            })
        return rows

    # Pre-aggregation: scan session dirs + metadata.json
    from pipeline.scanner import scan
    import json

    state = scan(base_dir)
    rows = []
    for s in state["sessions"]:
        meta_path = Path(s["path"]) / "metadata.json"
        meta = {}
        if meta_path.exists():
            with open(meta_path) as f:
                meta = json.load(f)

        uuid = meta.get("uuid", s["name"])
        rows.append({
            "uuid": uuid,
            "session_name": meta.get("SessionName", s["name"]),
            "subject_name": meta.get("SubjectName", ""),
            "group": staged.get(uuid, staged.get(s["name"], "default")),
            "has_index": False,
        })
    return rows


# ── Routes ───────────────────────────────────────────────────────────────────

class GroupUpdate(BaseModel):
    base_dir: str
    assignments: dict[str, str]  # uuid -> group label


@router.get("/list")
def list_sessions(base_dir: str):
    try:
        return _session_rows(base_dir)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/groups")
def update_groups(req: GroupUpdate):
    """
    Persist group assignments.
    If moseq2-index.yaml exists, writes directly into it.
    Otherwise stages in group_assignments.yaml for later.
    """
    try:
        index = _load_index(req.base_dir)

        if index is not None:
            for entry in index.get("files", []):
                uuid = entry.get("uuid", "")
                if uuid in req.assignments:
                    entry["group"] = req.assignments[uuid]
            _save_index(req.base_dir, index)
        else:
            # Stage for when aggregation runs
            existing = _load_staged(req.base_dir)
            existing.update(req.assignments)
            _save_staged(req.base_dir, existing)

        return {"ok": True}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/groups/unique")
def unique_groups(base_dir: str):
    """Return the list of distinct group labels currently in use."""
    try:
        rows = _session_rows(base_dir)
        seen = []
        for r in rows:
            g = r["group"]
            if g not in seen:
                seen.append(g)
        return seen
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ── Fill groups from a spreadsheet ───────────────────────────────────────────

# Columns that can identify a session or a subject, in order of preference.
SESSION_KEYS = ("session", "session_name", "sessionname")
SUBJECT_KEYS = ("subject", "subject_name", "subjectname", "ear_tag", "animal_id", "mouse_id")
GROUP_GUESSES = ("group", "treatment", "condition", "genotype", "cohort")


class FromTableRequest(BaseModel):
    base_dir: str
    source_path: str
    group_column: Optional[str] = None


def _norm(v) -> str:
    s = str(v).strip()
    return s[:-2] if s.endswith(".0") and s[:-2].isdigit() else s


def groups_from_table(rows: list[dict], df) -> dict:
    """Match sessions to table rows and propose a group for each.

    Matches on session name if the table has a session column that hits any
    session, otherwise on subject name (ear tag / animal id). Returns the
    proposal without saving it.
    """
    import pandas as pd

    df = df.copy()
    df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
    columns = list(df.columns)

    candidates = []
    for col in SESSION_KEYS:
        if col in columns:
            candidates.append((col, "session_name"))
    for col in SUBJECT_KEYS:
        if col in columns:
            candidates.append((col, "subject_name"))
    if not candidates:
        raise ValueError(
            "The table needs a column naming the session (session) or the mouse "
            "(subject, ear_tag, animal_id or mouse_id)."
        )

    # Pick the key column that matches the most sessions.
    best = None
    for col, field in candidates:
        values = set(df[col].dropna().map(_norm))
        hits = sum(1 for r in rows if _norm(r[field]) in values)
        if best is None or hits > best[2]:
            best = (col, field, hits)
    key_col, field, _ = best

    group_options = [c for c in columns if c != key_col]
    return {"key_column": key_col, "match_on": field, "columns": group_options, "_df": df}


def _apply_group_column(rows: list[dict], info: dict, group_column: str) -> dict:
    df, key_col, field = info["_df"], info["key_column"], info["match_on"]
    if group_column not in df.columns:
        raise ValueError(f"The table has no column '{group_column}'.")

    lookup: dict[str, set] = {}
    for key, group in zip(df[key_col], df[group_column]):
        if key is None or group is None or str(group).strip() in ("", "nan", "<NA>"):
            continue
        lookup.setdefault(_norm(key), set()).add(_norm(group))

    assignments, unmatched, conflicts = {}, [], []
    for r in rows:
        groups = lookup.get(_norm(r[field]))
        if not groups:
            unmatched.append(r["session_name"])
        elif len(groups) > 1:
            conflicts.append(f"{r[field]}: {', '.join(sorted(groups))}")
        else:
            assignments[r["uuid"]] = next(iter(groups))
    return {"assignments": assignments, "unmatched": unmatched, "conflicts": conflicts}


@router.post("/groups/from_table")
def groups_from_table_route(req: FromTableRequest):
    """Propose group labels from a CSV/TSV (e.g. a sample or behavior sheet).

    Nothing is saved: the UI shows the proposal and the user saves it.
    """
    import pandas as pd

    try:
        sep = "\t" if req.source_path.lower().endswith((".tsv", ".txt")) else ","
        df = pd.read_csv(req.source_path, sep=sep, dtype=str)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not read file: {e}")

    try:
        rows = _session_rows(req.base_dir)
        info = groups_from_table(rows, df)
        group_column = req.group_column
        if group_column is None:
            group_column = next((c for c in GROUP_GUESSES if c in info["columns"]), None)
        result = {
            "key_column": info["key_column"],
            "match_on": info["match_on"],
            "columns": info["columns"],
            "group_column": group_column,
            "assignments": {}, "unmatched": [], "conflicts": [],
        }
        if group_column:
            result.update(_apply_group_column(rows, info, group_column))
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
