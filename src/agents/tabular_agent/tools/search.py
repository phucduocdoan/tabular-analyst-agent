from __future__ import annotations

import json

from tools.sandbox import session_dir


async def search_tables_core(session_id: str, query: str, retrieve_fn=None) -> str:
    if retrieve_fn is not None:
        results = await retrieve_fn([query], None, 5)
    else:
        catalog_path = session_dir(session_id) / "catalog.json"
        if not catalog_path.exists():
            return json.dumps([])
        from rag.retriever.hybrid import load_hybrid_retriever
        results = [
            {"csv_path": r.csv_path, "description": "", "score": round(r.score, 3)}
            for r in load_hybrid_retriever(catalog_path).retrieve(query, top_k=5)
        ]
    return json.dumps(results, ensure_ascii=False)
