"""Regression checks for approval, context boundaries, and model accounting."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agents.supervisor_agent import delegate_revision_search
from graph import builder, route_after_review
from models.ollama_models import LocalModelFallback
from schemas.planner_schema import PlannerOutput
from schemas.reviewer_schema import ReviewDecision
from tools import research_db
from utils.workflow_runtime import MODEL_CALLS, handoff


class WorkflowUpgradeTests(unittest.TestCase):
    def test_late_approval_answers_offline_without_search(self):
        graph = builder.compile(checkpointer=InMemorySaver())
        config = {'configurable': {'thread_id': 'expired'}}

        def model_answer(model, messages, **kwargs):
            return ReviewDecision(verdict='APPROVED') if model.structured else AIMessage(
                content='Python releases can introduce language features and runtime improvements.')

        with patch('agents.planner_agent.reasoning_model') as planner, \
                patch('agents.supervisor_agent.search_research_reports') as recall, \
                patch('agents.parallel_research.search_web') as web, \
                patch.object(LocalModelFallback, 'invoke', model_answer), \
                patch('utils.workflow_runtime.time.time', return_value=100) as clock:
            recall.invoke.return_value = '[]'
            planner.with_structured_output.return_value.invoke.return_value = PlannerOutput(
                plan='Check recent changes', is_simple=False, research_tasks=['Python recent changes'])
            graph.invoke({'query': 'What changed in Python recently?'}, config)
            pending = graph.get_state(config)
            self.assertEqual(pending.interrupts[0].value['deadline'], 130)
            self.assertTrue(pending.values['supervisor_context'])
            clock.return_value = 131
            result = graph.invoke(Command(resume={'action': 'approve'}), config)
            web.assert_not_called()
            self.assertFalse(result['web_approval'])
            self.assertEqual(result['approval_status'], 'expired')
            self.assertIn('Current details could not be verified', result['final_output'])
            self.assertIn('runtime improvements', result['final_output'])

    def test_reset_preserves_visible_history_and_saved_memory(self):
        import main
        graph = builder.compile(checkpointer=InMemorySaver())
        thread = 'reset-test'
        config = {'configurable': {'thread_id': thread}}
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, \
                patch.object(research_db, 'DB_PATH', Path(tmp) / 'test.sqlite3'), \
                patch.object(main, 'graph', graph):
            research_db.record_turn(thread, 'Earlier question', 'Previous answer')
            report_id = research_db.save_report(thread, 'Prior topic', 'Saved report', [])
            graph.update_state(config, {'query': 'Pending', 'research_tasks': ['Lookup']},
                               as_node='prepare_batch_approval')
            graph.invoke(None, config)
            self.assertTrue(graph.get_state(config).interrupts)
            main.reset_context(thread)
            self.assertFalse(graph.get_state(config).interrupts)
            self.assertEqual(len(research_db.conversation_history(thread)), 1)
            self.assertEqual(main.make_payload('New question', thread_id=thread)['chat_history'], [])
            self.assertEqual(research_db.get_report(report_id)['report'], 'Saved report')
            research_db.record_turn(thread, 'After reset', 'New answer')
            self.assertEqual(main.make_payload('Follow-up', thread_id=thread)['chat_history'][0]['query'],
                             'After reset')

    def test_structured_model_keeps_actual_usage(self):
        model = Mock(model='test-ollama', num_ctx=8192)
        model.with_structured_output.return_value.invoke.return_value = {
            'raw': AIMessage(content='', usage_metadata={'input_tokens': 101, 'output_tokens': 23,
                                                         'total_tokens': 124}),
            'parsed': ReviewDecision(verdict='APPROVED'), 'parsing_error': None,
        }
        calls = []
        token = MODEL_CALLS.set(calls)
        try:
            result = LocalModelFallback(model).with_structured_output(ReviewDecision).invoke([])
        finally:
            MODEL_CALLS.reset(token)
        self.assertEqual(result.verdict, 'APPROVED')
        self.assertEqual(calls, [{'model': 'test-ollama', 'capacity': 8192, 'input': 101, 'output': 23}])

    def test_followups_are_distinct_and_bounded(self):
        state = {'query': 'Maya history', 'review_feedback': 'Missing evidence on trade.'}
        first = delegate_revision_search(state)
        second = delegate_revision_search({**state, **first})
        self.assertEqual(len(set(second['followup_queries'])), 2)
        self.assertEqual(route_after_review(second), 'writer')
        self.assertFalse(delegate_revision_search({**state, **second})['supervisor_revision_search'])

    def test_handoff_redacts_secrets_and_keeps_output(self):
        trace = handoff({'draft': 'Useful result. TAVILY_API_KEY=tvly-private'})
        self.assertIn('Useful result', trace['draft'])
        self.assertNotIn('tvly-private', trace['draft'])
