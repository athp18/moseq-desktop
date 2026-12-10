"""Feature-by-measure correlation with Benjamini-Hochberg FDR correction."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

METHODS = ("spearman", "pearson")


def bh_fdr(pvals: np.ndarray) -> np.ndarray:
    """Benjamini-Hochberg adjusted p-values. NaNs are passed through."""
    p = np.asarray(pvals, dtype=float)
    out = np.full_like(p, np.nan)
    ok = ~np.isnan(p)
    m = ok.sum()
    if m == 0:
        return out
    pv = p[ok]
    order = np.argsort(pv)
    ranked = pv[order] * m / np.arange(1, m + 1)
    # Enforce monotonicity from the largest p downwards
    ranked = np.minimum.accumulate(ranked[::-1])[::-1]
    adj = np.empty(m)
    adj[order] = np.clip(ranked, 0, 1)
    out[ok] = adj
    return out


def _corr(x: np.ndarray, y: np.ndarray, method: str) -> tuple[float, float]:
    if np.nanstd(x) == 0 or np.nanstd(y) == 0:
        return np.nan, np.nan
    if method == "spearman":
        r, p = stats.spearmanr(x, y)
    else:
        r, p = stats.pearsonr(x, y)
    return float(r), float(p)


def correlate(
    features: pd.DataFrame,
    measures: pd.DataFrame,
    method: str = "spearman",
    min_n: int = 5,
) -> pd.DataFrame:
    """Correlate every feature column against every measure column.

    ``features`` and ``measures`` must share an index (the unit of analysis,
    e.g. animal or animal x timepoint); rows are aligned on it. Pairs are
    computed on rows where both values are present, and skipped when fewer
    than ``min_n`` remain. P-values are FDR-corrected within each measure,
    matching how the analysis is usually reported (one family per assay).

    Returns a long table: feature, measure, r, p, q, n.
    """
    if method not in METHODS:
        raise ValueError(f"method must be one of {METHODS}")

    shared = features.index.intersection(measures.index)
    f = features.loc[shared]
    m = measures.loc[shared]

    rows = []
    for meas in m.columns:
        y_all = m[meas].to_numpy(dtype=float)
        for feat in f.columns:
            x_all = f[feat].to_numpy(dtype=float)
            ok = ~np.isnan(x_all) & ~np.isnan(y_all)
            n = int(ok.sum())
            r, p = (np.nan, np.nan) if n < min_n else _corr(x_all[ok], y_all[ok], method)
            rows.append({"feature": feat, "measure": meas, "r": r, "p": p, "n": n})

    out = pd.DataFrame(rows, columns=["feature", "measure", "r", "p", "n"])
    out["q"] = np.nan
    for meas, idx in out.groupby("measure").groups.items():
        out.loc[idx, "q"] = bh_fdr(out.loc[idx, "p"].to_numpy())
    return out[["feature", "measure", "r", "p", "q", "n"]]
