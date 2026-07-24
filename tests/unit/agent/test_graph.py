"""TabularAgent instantiation + graph node presence."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from agents.tabular_agent.agent import TabularAgent


def test_tabular_agent_instantiation():
    with patch("agents.tabular_agent.agent.get_chat_model", return_value=MagicMock()), \
         patch("agents.tabular_agent.solve_agent.agent.get_catalog_llm", return_value=MagicMock()):
        agent = TabularAgent(session_id="test_session", schema_mode="bctc")

    assert agent._session_id == "test_session"
    assert agent._schema_mode == "bctc"
    assert agent._graph is not None
    assert agent._solve_agent.graph is not None


def test_tabular_agent_graph_has_deterministic_nodes():
    with patch("agents.tabular_agent.agent.get_chat_model", return_value=MagicMock()), \
         patch("agents.tabular_agent.solve_agent.agent.get_catalog_llm", return_value=MagicMock()):
        agent = TabularAgent(session_id="test_session2")

    nodes = set(agent._graph.get_graph().nodes)
    for expected in {"intent", "chitchat", "rewrite", "retrieval",
                     "verify_coverage", "solve", "format_answer", "no_files"}:
        assert expected in nodes
    assert "agent" not in nodes
    assert "tools" not in nodes
