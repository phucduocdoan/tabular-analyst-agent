from __future__ import annotations

import numpy as np


def rrf_fuse(scores_list: list[np.ndarray], k: int = 60) -> np.ndarray:
    n = len(scores_list[0])
    result = np.zeros(n, dtype=np.float64)
    for scores in scores_list:
        scores = np.asarray(scores, dtype=np.float64)
        order = np.argsort(-scores)
        ranks = np.empty(n, dtype=np.int64)
        ranks[order] = np.arange(n)
        result += 1.0 / (k + ranks)
    return result
