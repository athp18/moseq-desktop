"""Aligning per-animal behavior with per-animal measures."""

from __future__ import annotations

import pandas as pd

from .samples import measure_columns


def align(
    behavior: pd.DataFrame,
    measures: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Put behavior and measures on the same index so rows line up.

    ``behavior`` is indexed by ``animal_id`` or (``animal_id``, ``timepoint``),
    as returned by ``usage_by_animal``. ``measures`` is a validated measures
    table with an ``animal_id`` column and optionally ``timepoint``.

    - Both have timepoints: rows match on animal and timepoint.
    - Only behavior has timepoints: allowed when each animal has a single
      timepoint (e.g. behavior was already filtered to one); otherwise the
      match would be ambiguous and a ValueError asks for a timepoint.
    - Only measures have timepoints: a ValueError, since sessions can't be
      placed in time.

    Returns (features, values) sharing one index, restricted to animals
    present in both.
    """
    beh_has_tp = "timepoint" in (behavior.index.names or [])
    meas_has_tp = "timepoint" in measures.columns
    values = measures.set_index(
        ["animal_id", "timepoint"] if meas_has_tp else ["animal_id"]
    )[measure_columns(measures)]

    if meas_has_tp and not beh_has_tp:
        raise ValueError(
            "The measures table has a 'timepoint' column but the sample sheet does not. "
            "Add timepoints to the sample sheet, or remove the column from the measures."
        )

    if beh_has_tp and not meas_has_tp:
        per_animal = behavior.groupby(level="animal_id").size()
        if (per_animal > 1).any():
            raise ValueError(
                "Animals have sessions at several timepoints, but the measures table has no "
                "'timepoint' column. Pick which timepoint's behavior to use."
            )
        behavior = behavior.droplevel("timepoint")

    shared = behavior.index.intersection(values.index)
    if len(shared) == 0:
        raise ValueError(
            "No animal IDs match between the sample sheet and the measures table."
        )
    return behavior.loc[shared], values.loc[shared]
