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


def rrf_merge_by_key(
    ranked_lists: list[list[dict]],
    key: str = "csv_path",
    k: int = 60,
    top_k: int = 5,
) -> list[dict]:
    scores: dict[str, float] = {}
    payload: dict[str, dict] = {}
    for lst in ranked_lists:
        for rank, item in enumerate(lst):
            kid = item.get(key)
            if not kid:
                continue
            scores[kid] = scores.get(kid, 0.0) + 1.0 / (k + rank)
            payload.setdefault(kid, item)
    ordered = sorted(scores.items(), key=lambda x: -x[1])[:top_k]
    return [{**payload[kid], "score": round(s, 4)} for kid, s in ordered]
