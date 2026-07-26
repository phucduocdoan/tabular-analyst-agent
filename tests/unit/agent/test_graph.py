"""TabularAgent instantiation + graph node presence."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from agents.tabular_agent.agent import TabularAgent


def test_tabular_agent_instantiation():
    with patch("agents.tabular_agent.agent.get_chat_model", return_value=MagicMock()):
        agent = TabularAgent(session_id="test_session", schema_mode="bctc")

    assert agent._session_id == "test_session"
    assert agent._schema_mode == "bctc"
    assert agent._workflow_mode == "chat"
    assert agent._graph is not None


def test_tabular_agent_chat_graph_has_deterministic_nodes():
    with patch("agents.tabular_agent.agent.get_chat_model", return_value=MagicMock()):
        agent = TabularAgent(session_id="test_session2")

    nodes = set(agent._graph.get_graph().nodes)
    for expected in {"orchestrate", "direct_answer", "retrieval",
                     "verify_coverage", "solve", "format_answer", "no_files"}:
        assert expected in nodes
    assert agent._workflow_mode == "chat"
    assert "plan_query" not in nodes
    assert "intent" not in nodes
    assert "enrich" not in nodes
    assert "chitchat" not in nodes
    assert "plan" not in nodes
    assert "rewrite" not in nodes
    assert "agent" not in nodes
    assert "tools" not in nodes


def test_tabular_agent_competition_graph_uses_plan_query_entrypoint():
    with patch("agents.tabular_agent.agent.get_chat_model", return_value=MagicMock()):
        agent = TabularAgent(session_id="test_session3", workflow_mode="competition")

    graph = agent._graph.get_graph()
    nodes = set(graph.nodes)
    assert "plan_query" in nodes
    assert "orchestrate" not in nodes
    assert "direct_answer" not in nodes
    assert "chitchat" not in nodes
    assert agent._workflow_mode == "competition"
