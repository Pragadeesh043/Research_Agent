"""Deterministic workflow checks. No Ollama, live search, or user ledger writes."""
import unittest
from unittest.mock import patch

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agents.planner_agent import planner_agent
from agents.supervisor_agent import delegate_initial_tasks, delegate_revision_search, dispatch_research
from graph import MAX_REVISIONS, builder, route_after_planner, route_after_review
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
                patch('agents.supervisor_agent.search_research_reports') as recall, \
                patch('agents.parallel_research.search_web') as search:
            recall.invoke.return_value = '[]'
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
        for query, expected in [('Explain SQLAlchemy rollback', 'writer'),
                                ('What is the lunar station access code?', 'no_evidence')]:
            with self.subTest(expected=expected), patch('agents.planner_agent.reasoning_model') as model, \
                    patch('agents.supervisor_agent.search_research_reports') as search:
                state = {'query': query, 'documents_attached': True, 'document_notes': '',
                         'document_chunks': [{'source': 'handbook.md', 'chunk': 1,
                                              'text': 'SQLAlchemy rollback discards uncommitted work.'}]}
                state.update(planner_agent(state, {}))
                state.update(delegate_initial_tasks(state))
                self.assertEqual(route_after_planner(state), expected)
                model.with_structured_output.assert_not_called()
                search.invoke.assert_not_called()

    def test_supervisor_dispatches_approved_tasks_and_targeted_followup(self):
        sends = dispatch_research({'approved_research_tasks': ['First topic', 'Second topic']})
        self.assertEqual([(item.node, item.arg['task']) for item in sends],
                         [('parallel_search', 'First topic'), ('parallel_search', 'Second topic')])
        followup = delegate_revision_search({'query': 'Maya history', 'review_feedback': 'Missing evidence about trade.'})
        call = followup['messages'][0].tool_calls[0]
        self.assertEqual(call['name'], 'tavily_search')
        self.assertIn('trade', call['args']['query'])
        self.assertTrue(followup['supervisor_revision_search'])

    def test_revision_routing_and_limit(self):
        for state, expected in [
            ({'revision_needs_research': True}, 'supervisor_followup'),
            ({'revision_needs_research': False}, 'writer'),
            ({'revision_needs_research': True, 'is_simple': True}, 'writer'),
            ({'revision_needs_research': True, 'revision_count': MAX_REVISIONS}, 'polisher'),
        ]:
            with self.subTest(state=state):
                self.assertEqual(route_after_review(state), expected)


if __name__ == '__main__':
    unittest.main()
