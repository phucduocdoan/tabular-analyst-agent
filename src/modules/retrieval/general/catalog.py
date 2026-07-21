"""G-1 · GeneralCatalogBuilder.

Auto-build catalog from any CSV/XLSX directory — no naming convention required.
Per file: WorkbookProfiler → compact summary → LLM description + keywords.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from langchain.chat_models import init_chat_model

from config import settings
from tools.profiler import WorkbookProfiler

_GLOB_PATTERNS = ("*.csv", "*.xlsx", "*.xls")


def _compact_profile(profile_json: str) -> str:
    """Extract searchable subset from full profiler output."""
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
        {
            "filename": p.get("filename", ""),
            "format": sheet.get("format", "normal"),
            "columns": cols,
        },
        ensure_ascii=False,
    )


def _key_items_from_profile(profile_json: str) -> list[str]:
    """Collect string sample values to boost BM25 recall."""
    try:
        p = json.loads(profile_json)
    except Exception:
        return []
    items: list[str] = []
    sheet = p.get("sheets", [{}])[0]
    for c in sheet.get("columns", []):
        items.extend(c.get("examples", []))
    return list(dict.fromkeys(items))[:20]  # deduplicate, cap at 20


def _llm_describe(compact: str, model) -> tuple[str, list[str]]:
    """Call LLM once to get description + keyword tags for a file."""
    prompt = (
        "Profile file CSV/XLSX dưới đây. "
        "Trả về JSON (không markdown, không giải thích):\n"
        '{"description": "<1 câu tiếng Việt mô tả nội dung file>", '
        '"keywords": ["tag1", "tag2", ...]}\n\n'
        f"Profile:\n{compact}"
    )
    response = model.invoke([{"role": "user", "content": prompt}])
    text = str(response.content).strip()
    # Strip accidental markdown fences
    if text.startswith("```"):
        text = text.split("```")[1].lstrip("json").strip()
    try:
        obj = json.loads(text)
        return str(obj.get("description", "")), list(obj.get("keywords", []))
    except Exception:
        return text[:200], []


class GeneralCatalogBuilder:
    def __init__(self) -> None:
        self._profiler = WorkbookProfiler()
        self._model = init_chat_model(
            model=settings.gemini_model,
            model_provider="google_genai",
            google_api_key=settings.google_api_key,
        )

    def build(self, data_dir: str, cache_path: str | None = None) -> list[dict]:
        """Profile all CSV/XLSX files in data_dir/data/ and generate LLM descriptions.

        Incremental: if cache_path exists, skip files already catalogued.
        """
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
                compact = _compact_profile(profile_json)
                key_items = _key_items_from_profile(profile_json)
                description, keywords = _llm_describe(compact, self._model)
                # Also include column names as keywords for BM25
                col_names = [c["name"] for c in json.loads(compact).get("columns", [])]
                keywords = list(dict.fromkeys(keywords + col_names))
                entry = {
                    "doc_id": fpath.stem,
                    "csv_path": rel,
                    "description": description,
                    "keywords": keywords,
                    "key_items": key_items,
                }
                catalog.append(entry)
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

    @staticmethod
    def save(catalog: list[dict], path: str) -> None:
        Path(path).write_text(
            json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"Saved {len(catalog)} entries → {path}")

    @staticmethod
    def load(path: str) -> list[dict]:
        return json.loads(Path(path).read_text(encoding="utf-8"))


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Build general catalog from CSV/XLSX directory")
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    builder = GeneralCatalogBuilder()
    catalog = builder.build(args.data_dir, cache_path=args.output)
    GeneralCatalogBuilder.save(catalog, args.output)


if __name__ == "__main__":
    _cli()
