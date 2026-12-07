"""Deterministic workflow checks. No Ollama, live search, or user ledger writes."""
import unittest
from unittest.mock import patch

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agents.planner_agent import planner_agent
from graph import builder, route_after_planner, route_after_review
from schemas.planner_schema import PlannerOutput


class WorkflowRoutingTests(unittest.TestCase):
    def test_detailed_database_comparison_routes_directly(self):
        query = 'explain in depth about the postgres sql and how does it differ from sql lite in detail.'
        with patch('agents.planner_agent.reasoning_model') as model:
            result = planner_agent({'query': query}, {})
        model.with_structured_output.assert_not_called()
        self.assertEqual(route_after_planner(result), 'writer')

    def test_current_query_requires_approval_even_if_model_calls_it_simple(self):
        with patch('agents.planner_agent.reasoning_model') as model, \
                patch('agents.planner_agent.search_reports', return_value=[]), \
                patch('agents.parallel_research.search_web') as search:
            model.with_structured_output.return_value.invoke.return_value = PlannerOutput(
                plan='Research releases', is_simple=True, research_tasks=['Language changes', 'Performance changes'])
            graph = builder.compile(checkpointer=InMemorySaver())
            config = {'configurable': {'thread_id': 'current-rejection'}}
            graph.invoke({'query': 'What changed in Python recently?'}, config)
            self.assertTrue(graph.get_state(config).interrupts)
            search.assert_not_called()
            result = graph.invoke(Command(resume={'action': 'reject'}), config)
            self.assertIn('declined', result['final_output'])
            search.assert_not_called()

    def test_document_evidence_routes_without_model_or_database(self):
        for notes, expected in [('Handbook passage', 'writer'), ('', 'no_evidence')]:
            with self.subTest(expected=expected), patch('agents.planner_agent.reasoning_model') as model, \
                    patch('agents.planner_agent.search_reports') as search:
                state = {'query': 'Use only the handbook', 'documents_attached': True,
                         'document_chunks': [{'source': 'handbook.md'}], 'document_notes': notes}
                state.update(planner_agent(state, {}))
                self.assertEqual(route_after_planner(state), expected)
                model.with_structured_output.assert_not_called()
                search.assert_not_called()

    def test_revision_routing_and_limit(self):
        for state, expected in [
            ({'revision_needs_research': True}, 'researcher'),
            ({'revision_needs_research': False}, 'writer'),
            ({'revision_needs_research': True, 'is_simple': True}, 'writer'),
            ({'revision_needs_research': True, 'revision_count': 3}, 'polisher'),
        ]:
            with self.subTest(state=state):
                self.assertEqual(route_after_review(state), expected)


if __name__ == '__main__':
    unittest.main()
