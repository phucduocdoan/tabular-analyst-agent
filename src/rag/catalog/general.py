"""General catalog builder for arbitrary CSV/XLSX directories.

Per file: WorkbookProfiler → compact summary → LLM description + keywords.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from llm.factory import get_catalog_llm
from rag.catalog.prompt import DESCRIBE
from tools.profiler import WorkbookProfiler

_GLOB_PATTERNS = ("*.csv", "*.xlsx", "*.xls")


def _compact_profile(profile_json: str) -> str:
    try:
        p = json.loads(profile_json)
    except Exception:
        return profile_json[:500]

    sheet = p.get("sheets", [{}])[0]
    cols = []
    for c in sheet.get("columns", []):
        entry: dict = {"name": c["name"], "type": c.get("dtype", "")}
        if c.get("examples"):
            entry["examples"] = c["examples"][:3]
        cols.append(entry)

    return json.dumps(
        {"filename": p.get("filename", ""), "format": sheet.get("format", "normal"), "columns": cols},
        ensure_ascii=False,
    )


def _key_items_from_profile(profile_json: str) -> list[str]:
    try:
        p = json.loads(profile_json)
    except Exception:
        return []
    items: list[str] = []
    sheet = p.get("sheets", [{}])[0]
    for c in sheet.get("columns", []):
        items.extend(c.get("examples", []))
    return list(dict.fromkeys(items))[:20]


def _llm_describe(compact: str, model) -> tuple[str, list[str]]:
    prompt = DESCRIBE.format(compact=compact)
    response = model.invoke([{"role": "user", "content": prompt}])
    text = str(response.content).strip()
    if text.startswith("```"):
        text = text.split("```")[1].lstrip("json").strip()
    try:
        obj = json.loads(text)
        return str(obj.get("description", "")), list(obj.get("keywords", []))
    except Exception:
        return text[:200], []


def build_catalog_entry(profile_json: str, model) -> dict:
    """Shared preprocessing: profile → {description, keywords (+ column names), key_items}."""
    compact = _compact_profile(profile_json)
    key_items = _key_items_from_profile(profile_json)
    description, keywords = _llm_describe(compact, model)
    try:
        col_names = [c["name"] for c in json.loads(compact).get("columns", [])]
    except Exception:
        col_names = []
    keywords = list(dict.fromkeys(keywords + col_names))
    return {"description": description, "keywords": keywords, "key_items": key_items}


def build_index_text(entry: dict) -> str:
    """Canonical text used for both semantic embedding and lexical (BM25) indexing."""
    parts = [
        entry.get("description", ""),
        " ".join(entry.get("keywords", [])),
        " ".join(entry.get("key_items", [])),
    ]
    return " ".join(p for p in parts if p)


class GeneralCatalogBuilder:
    def __init__(self) -> None:
        self._profiler = WorkbookProfiler()
        self._model = get_catalog_llm()

    def build(self, data_dir: str, cache_path: str | None = None) -> list[dict]:
        existing: dict[str, dict] = {}
        if cache_path and Path(cache_path).exists():
            for entry in json.loads(Path(cache_path).read_text(encoding="utf-8")):
                existing[entry["csv_path"]] = entry

        data_subdir = Path(data_dir) / "data"
        if not data_subdir.exists():
            data_subdir = Path(data_dir)

        files: list[Path] = []
        for pat in _GLOB_PATTERNS:
            files.extend(data_subdir.glob(pat))
        files = sorted(set(files))

        catalog: list[dict] = []
        for fpath in files:
            rel = f"data/{fpath.name}"
            if rel in existing:
                catalog.append(existing[rel])
                print(f"  [cache] {fpath.name}")
                continue

            print(f"  [profile] {fpath.name} ...", end=" ", flush=True)
            try:
                profile_json = self._profiler.profile(str(fpath))
                entry = build_catalog_entry(profile_json, self._model)
                catalog.append({"doc_id": fpath.stem, "csv_path": rel, **entry})
                print("ok")
            except Exception as exc:
                print(f"error: {exc}")
                catalog.append({
                    "doc_id": fpath.stem,
                    "csv_path": rel,
                    "description": fpath.stem,
                    "keywords": [fpath.stem],
                    "key_items": [],
                })

        return catalog


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Build general catalog from CSV/XLSX directory")
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    builder = GeneralCatalogBuilder()
    catalog = builder.build(args.data_dir, cache_path=args.output)
    Path(args.output).write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    _cli()
