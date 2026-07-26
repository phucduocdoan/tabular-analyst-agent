"""Batch pipeline runner — output schema."""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch


def test_pipeline_output_has_required_fields(catalog_path, mock_data_dir):
    """run_batch result must contain id, question, relevant_docs, relevant_tables, csv_path, answer."""
    from schemas.retrieval import RetrievedTable

    tables = [RetrievedTable(
        doc_id="VNM_kqkd_2024",
        csv_path="data/VNM_2024_bctc.csv",
        score=0.9,
        report_type="income_statement",
    )]
    mock_retriever = MagicMock()
    mock_retriever.retrieve.return_value = tables

    questions = [{"id": "q1", "question": "Doanh thu VNM 2024?"}]

    mock_agent = MagicMock()
    mock_agent.run = AsyncMock(return_value=(9876543.0, "result = 9876543.0\nprint(result)", tables))

    with patch("pipeline.runner.load_inmemory_retriever", return_value=mock_retriever), \
         patch("pipeline.runner.TabularAgent", return_value=mock_agent):

        with tempfile.TemporaryDirectory() as tmpdir:
            q_path = os.path.join(tmpdir, "q.json")
            Path(q_path).write_text(json.dumps(questions), encoding="utf-8")
            from pipeline.runner import run_batch
            results = asyncio.run(run_batch(q_path, str(catalog_path), str(mock_data_dir)))

    assert len(results) == 1
    pred = results[0]
    for field in ("id", "question", "relevant_docs", "relevant_tables", "csv_path", "answer", "pandas_query"):
        assert field in pred, f"Missing field: {field}"
    assert pred["question"] == "Doanh thu VNM 2024?"
    assert pred["answer"] == 9876543.0
    assert pred["csv_path"] == "data/VNM_2024_bctc.csv"
    assert pred["relevant_tables"] == ["VNM_kqkd_2024|0"]
