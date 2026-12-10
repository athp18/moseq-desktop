"""Keep moseq2-index.yaml's pca_path pointing at the PCA scores.

moseq2-viz (Analyze) reads the scores from the index's pca_path, resolved
relative to the index file. MoSeq's own apply-pca CLI sets it; the app calls
the PCA functions directly, so it has to set it itself.
"""
from pathlib import Path
from typing import Optional

import yaml

SCORES_REL = "_pca/pca_scores.h5"


def ensure_pca_path(base_dir: str) -> Optional[str]:
    """Point pca_path at the project's PCA scores if it isn't already valid.

    Returns the pca_path now in the index, or None if there is no index or
    no scores file to point at. Leaves a valid existing path untouched.
    """
    base = Path(base_dir)
    index_file = base / "moseq2-index.yaml"
    scores = base / SCORES_REL
    if not index_file.exists():
        return None

    with open(index_file) as f:
        index = yaml.safe_load(f) or {}

    current = index.get("pca_path")
    if current and (base / current).is_file():  # absolute paths survive the join
        return current
    if not scores.is_file():
        return current or None

    index["pca_path"] = SCORES_REL
    with open(index_file, "w") as f:
        yaml.safe_dump(index, f, sort_keys=False)
    return SCORES_REL
