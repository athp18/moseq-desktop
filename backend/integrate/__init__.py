"""
Multimodal integration for MoSeq output.

Pure analysis code: no FastAPI, no project-directory conventions. The desktop
backend calls into this package, and it is kept separate so it can later be
published as its own library or CLI.

Data model
----------
- Sample sheet: one row per recording session, linking it to an animal.
  Required columns: ``session``, ``animal_id``. Optional: ``timepoint``,
  ``group`` and any other covariates.
- Measures table: one row per animal (optionally per animal and timepoint),
  with one numeric column per measurement (assay scores, lesion volume, ...).
  Required column: ``animal_id``. Optional: ``timepoint``.
"""

from .samples import load_sample_sheet, load_measures, SampleSheetError
from .behavior import usage_by_session, usage_by_animal
from .correlate import correlate, bh_fdr
from .link import align

__all__ = [
    "load_sample_sheet",
    "load_measures",
    "SampleSheetError",
    "usage_by_session",
    "usage_by_animal",
    "align",
    "correlate",
    "bh_fdr",
]
