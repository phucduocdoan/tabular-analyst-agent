"""TabularAgent instantiation + graph node presence."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from agents.tabular_agent.agent import TabularAgent


def _make_mock_model():
    mock_model = MagicMock()
    mock_model.bind_tools.return_value = mock_model
    return mock_model


def test_tabular_agent_instantiation():
    with patch("agents.tabular_agent.agent.get_chat_model", return_value=_make_mock_model()), \
         patch("agents.tabular_agent.tools.registry.execute_python_code"):
        agent = TabularAgent(session_id="test_session", schema_mode="bctc")

    assert agent._session_id == "test_session"
    assert agent._schema_mode == "bctc"
    assert agent._graph is not None


def test_tabular_agent_graph_has_nodes():
    with patch("agents.tabular_agent.agent.get_chat_model", return_value=_make_mock_model()), \
         patch("agents.tabular_agent.tools.registry.execute_python_code"):
        agent = TabularAgent(session_id="test_session2")

    nodes = list(agent._graph.get_graph().nodes)
    assert "agent" in nodes
    assert "tools" in nodes
