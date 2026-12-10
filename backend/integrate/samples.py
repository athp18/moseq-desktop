"""Loading and validating the sample sheet and per-animal measure tables."""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

SAMPLE_REQUIRED = ("session", "animal_id")
MEASURE_REQUIRED = ("animal_id",)
KEY_COLUMNS = ("animal_id", "timepoint")

# Other names a measures table may use for the animal ID, in order of
# preference. ear_tag comes first: in our cohorts it is the MoSeq SubjectName.
ANIMAL_ID_ALIASES = ("ear_tag", "subject", "subject_name", "mouse_id", "mouse", "animal")


class SampleSheetError(ValueError):
    """Raised when a sample sheet or measures table fails validation.

    ``problems`` holds one human-readable message per issue found.
    """

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("; ".join(problems))


def _read_table(path: str | Path) -> pd.DataFrame:
    path = Path(path)
    if path.suffix.lower() in (".tsv", ".txt"):
        df = pd.read_csv(path, sep="\t", dtype=str)
    else:
        df = pd.read_csv(path, dtype=str)
    # Normalise headers: strip whitespace, lowercase, spaces -> underscores
    df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
    # Strip whitespace from every cell and treat empty strings as missing
    for c in df.columns:
        df[c] = df[c].str.strip().replace("", pd.NA)
    return df


def _check_required(df: pd.DataFrame, required: tuple[str, ...], what: str) -> list[str]:
    problems = []
    for col in required:
        if col not in df.columns:
            problems.append(f"{what} is missing the required column '{col}'")
        elif df[col].isna().any():
            rows = (df.index[df[col].isna()] + 2).tolist()  # +2: header row, 1-based
            problems.append(f"{what} has empty '{col}' values on rows {_fmt_rows(rows)}")
    return problems


def _fmt_rows(rows: list[int], limit: int = 8) -> str:
    shown = ", ".join(str(r) for r in rows[:limit])
    return shown + (f" and {len(rows) - limit} more" if len(rows) > limit else "")


def load_sample_sheet(path: str | Path) -> pd.DataFrame:
    """Read a sample sheet CSV/TSV and validate it.

    Every column is kept as a string. Raises ``SampleSheetError`` listing all
    problems found, not just the first.
    """
    df = _read_table(path)
    problems = _check_required(df, SAMPLE_REQUIRED, "Sample sheet")
    if not problems:
        dupes = df["session"][df["session"].duplicated()].unique().tolist()
        if dupes:
            problems.append(
                f"Sample sheet lists these sessions more than once: {', '.join(dupes[:8])}"
            )
    if problems:
        raise SampleSheetError(problems)
    return df.reset_index(drop=True)


def load_measures(path: str | Path) -> pd.DataFrame:
    """Read a per-animal measures table and validate it.

    The animal ID column may be ``animal_id`` or one of ``ANIMAL_ID_ALIASES``
    (e.g. ``ear_tag``, ``mouse_id``); it is renamed to ``animal_id``. Other ID
    columns and columns with no numbers at all (treatment, sex, ...) are
    descriptive and are dropped. Every remaining column must be numeric
    (blank cells are allowed and become NaN); a column that is mostly numbers
    with a few stray words is reported as an error, since that is usually a
    typo. ``df.attrs`` records ``id_column`` and ``skipped_columns``.
    """
    df = _read_table(path)
    problems: list[str] = []
    skipped: list[str] = []

    id_column = "animal_id" if "animal_id" in df.columns else next(
        (c for c in ANIMAL_ID_ALIASES if c in df.columns), None)
    if id_column is None:
        problems.append(
            "Measures table needs an animal ID column: animal_id, or one of "
            + ", ".join(ANIMAL_ID_ALIASES)
        )
    else:
        skipped = [c for c in ("animal_id", *ANIMAL_ID_ALIASES)
                   if c in df.columns and c != id_column]
        df = df.drop(columns=skipped).rename(columns={id_column: "animal_id"})
        problems += _check_required(df, MEASURE_REQUIRED, "Measures table")

    keys = [c for c in KEY_COLUMNS if c in df.columns]

    value_cols = []
    for col in [c for c in df.columns if c not in keys]:
        numeric = pd.to_numeric(df[col], errors="coerce")
        present = df[col].notna()
        if present.any() and numeric[present].isna().all():
            skipped.append(col)          # descriptive text column
            continue
        bad = present & numeric.isna()
        if bad.any():
            rows = (df.index[bad] + 2).tolist()
            problems.append(
                f"Measures column '{col}' has non-numeric values on rows {_fmt_rows(rows)}"
            )
        else:
            df[col] = numeric.astype(float)
        value_cols.append(col)

    if not value_cols and not problems:
        problems.append("Measures table has no numeric measurement columns besides the ID columns")

    if not problems and keys:
        dupes = df.duplicated(subset=keys)
        if dupes.any():
            rows = (df.index[dupes] + 2).tolist()
            key_desc = " + ".join(keys)
            problems.append(
                f"Measures table repeats the same {key_desc} on rows {_fmt_rows(rows)}"
            )

    if problems:
        raise SampleSheetError(problems)
    out = df[keys + value_cols].reset_index(drop=True)
    out.attrs["id_column"] = id_column
    out.attrs["skipped_columns"] = skipped
    return out


def measure_columns(measures: pd.DataFrame) -> list[str]:
    """The numeric measurement columns of a validated measures table."""
    return [c for c in measures.columns if c not in KEY_COLUMNS]


_TIMEPOINT_PATTERNS = (
    (re.compile(r"(?<![a-z0-9])(bsl|baseline)(?![a-z])", re.I), lambda m: "BSL"),
    (re.compile(r"(?<![0-9])(\d+)[\s_-]*dpi(?![a-z])", re.I), lambda m: f"{int(m.group(1))}DPI"),
)


def guess_timepoint(*texts: str) -> str | None:
    """Find a BSL / <n>DPI timepoint in session names or paths, if one is there."""
    for text in texts:
        for pattern, label in _TIMEPOINT_PATTERNS:
            m = pattern.search(text or "")
            if m:
                return label(m)
    return None


def sheet_from_index(index: dict) -> pd.DataFrame:
    """Build a sample sheet from a moseq2-index.yaml (already parsed).

    One row per session: session (SessionName), animal_id (SubjectName),
    timepoint (guessed from the session name or folder, else empty) and group.
    If SessionNames repeat (some labs put the timepoint there), ``session``
    holds the uuid instead and the name is kept in ``session_name``.
    Raises ``SampleSheetError`` if the index can't give a usable sheet.
    """
    rows = []
    for entry in index.get("files") or []:
        meta = entry.get("metadata") or {}
        paths = entry.get("path") or []
        if isinstance(paths, str):
            paths = [paths]
        session = str(meta.get("SessionName") or entry.get("uuid") or "").strip()
        subject = str(meta.get("SubjectName") or "").strip()
        folders = [str(Path(p).parent) for p in paths]
        rows.append({
            "uuid": str(entry.get("uuid") or session),
            "session": session,
            "animal_id": subject or None,
            "timepoint": guess_timepoint(session, *folders),
            "group": entry.get("group"),
        })

    if not rows:
        raise SampleSheetError(["The index lists no sessions"])

    df = pd.DataFrame(rows, columns=["uuid", "session", "animal_id", "timepoint", "group"])
    problems = []
    no_subject = df.loc[df["animal_id"].isna(), "session"].tolist()
    if no_subject:
        problems.append(
            f"These sessions have no SubjectName (ear tag) in their metadata: {', '.join(no_subject[:8])}"
            + (f" and {len(no_subject) - 8} more" if len(no_subject) > 8 else "")
        )
    if problems:
        raise SampleSheetError(problems)
    if df["session"].duplicated().any():
        df = df.rename(columns={"session": "session_name", "uuid": "session"})
        df = df[["session", "session_name", "animal_id", "timepoint", "group"]]
    else:
        df = df.drop(columns="uuid")
    # Per animal: BSL, then days post-injury in order, then unknown
    order = df["timepoint"].map(
        lambda t: -1 if t == "BSL" else int(t[:-3]) if isinstance(t, str) and t.endswith("DPI") else 10**6
    )
    df = df.assign(_tp=order).sort_values(["animal_id", "_tp"], kind="stable")
    return df.drop(columns="_tp").reset_index(drop=True)
