"""Turning MoSeq statistics into per-session and per-animal feature matrices."""

from __future__ import annotations

import pandas as pd


def usage_by_session(
    stats_df: pd.DataFrame,
    session_names: dict[str, str] | None = None,
    syllable_col: str = "syllable",
    value_col: str = "usage",
) -> pd.DataFrame:
    """Pivot a long stats table into sessions x syllables.

    ``stats_df`` is the moseq2-viz behavioral statistics table, with one row
    per (uuid, syllable). ``session_names`` maps uuid -> SessionName; when
    given, the index uses session names, otherwise uuids.
    """
    for col in ("uuid", syllable_col, value_col):
        if col not in stats_df.columns:
            raise ValueError(f"Statistics table has no '{col}' column")

    wide = stats_df.pivot_table(
        index="uuid", columns=syllable_col, values=value_col, aggfunc="mean"
    ).fillna(0.0)
    wide.columns = [int(c) for c in wide.columns]
    wide = wide.sort_index(axis=1)

    if session_names:
        wide.index = [session_names.get(u, u) for u in wide.index]
    wide.index.name = "session"
    return wide


def usage_by_animal(
    session_usage: pd.DataFrame,
    sample_sheet: pd.DataFrame,
    timepoint: str | None = None,
) -> tuple[pd.DataFrame, list[str]]:
    """Average session usage per animal (and timepoint, if the sheet has one).

    Sessions are matched to the sample sheet's ``session`` column. Returns
    the per-animal matrix (MultiIndex ``animal_id`` [, ``timepoint``]) and the
    list of sheet sessions that had no behavioral data.
    """
    sheet = sample_sheet.copy()
    if "timepoint" in sheet.columns and sheet["timepoint"].isna().all():
        sheet = sheet.drop(columns="timepoint")  # e.g. built from the index, not filled in yet
    if timepoint is not None:
        if "timepoint" not in sheet.columns:
            raise ValueError("A timepoint was selected, but the sample sheet has no 'timepoint' column")
        sheet = sheet[sheet["timepoint"] == timepoint]
        if sheet.empty:
            raise ValueError(f"No sessions in the sample sheet have timepoint '{timepoint}'")

    missing = sorted(set(sheet["session"]) - set(session_usage.index))
    sheet = sheet[sheet["session"].isin(session_usage.index)]
    if sheet.empty:
        raise ValueError(
            "None of the sample sheet's sessions match the modeled sessions. "
            "Check that the 'session' column uses the session names (or uuids) from the index file."
        )

    keys = ["animal_id"] + (["timepoint"] if "timepoint" in sheet.columns else [])
    joined = session_usage.loc[sheet["session"]].copy()
    for k in keys:
        joined[k] = sheet[k].values
    per_animal = joined.groupby(keys).mean()
    return per_animal, missing


def top_syllables(usage: pd.DataFrame, n: int) -> list[int]:
    """The ``n`` syllables with the highest mean usage across rows."""
    return usage.mean(axis=0).nlargest(n).index.tolist()
