import sqlite3
import time
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from langgraph.types import Command, Overwrite
from streamlit.testing.v1 import AppTest

from tools import research_db
from tools.research_mcp import get_research_report, open_saved_report, search_research_reports


class WorkspaceGraph:
    """Exercise the UI and persistence without calling Ollama or the web."""

    def __init__(self):
        self.states = {}
        self.payloads = {}

    def get_state(self, config):
        thread = config['configurable']['thread_id']
        return self.states.get(thread, SimpleNamespace(values={}, next=(), interrupts=()))

    def update_state(self, config, values, **kwargs):
        thread = config['configurable']['thread_id']
        values = {key: value.value if isinstance(value, Overwrite) else value
                  for key, value in values.items()}
        self.states[thread] = SimpleNamespace(values=values, next=(), interrupts=())

    def stream(self, payload, config, **kwargs):
        thread = config['configurable']['thread_id']
        if isinstance(payload, Command):
            assert self.get_state(config).interrupts
            query = self.get_state(config).values['query']
        else:
            self.payloads[thread] = payload
            query = payload['query']
            if query == 'Wait for approval':
                interrupt = SimpleNamespace(id='test-approval', value={
                    'deadline': time.time() + 300, 'name': 'parallel_web_research',
                    'args': {'queries': ['research topic']},
                })
                values = {key: value.value if isinstance(value, Overwrite) else value
                          for key, value in payload.items()}
                self.states[thread] = SimpleNamespace(values=values, next=('approve',), interrupts=(interrupt,))
                yield 'updates', {'__interrupt__': None}
                return
        self.update_state(config, {'query': query, 'final_output': f'Answer to {query}'})
        yield 'updates', {'writer': {}}


class ChatWorkspaceTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.db_path = Path(folder) / 'workspace.sqlite3'
        self.enterContext(patch.object(research_db, 'DB_PATH', self.db_path))

    def test_legacy_chats_and_activity_order(self):
        with closing(sqlite3.connect(self.db_path)) as db, db:
            db.executescript("""
                CREATE TABLE sessions (id TEXT PRIMARY KEY, created_at TEXT, active INTEGER);
                CREATE TABLE turns (id INTEGER PRIMARY KEY, thread_id TEXT,
                                    query TEXT, answer TEXT, created_at TEXT);
                INSERT INTO sessions VALUES ('saved-chat', '2025-01-01', 1);
                INSERT INTO turns VALUES (1, 'saved-chat', 'First question', 'First answer', '2025-01-02');
                INSERT INTO turns VALUES (2, 'standalone', 'Standalone query', 'Standalone answer', '2025-01-03');
            """)
        self.assertEqual(research_db.active_thread(), 'saved-chat')
        self.assertEqual([chat['id'] for chat in research_db.list_chats()], ['standalone', 'saved-chat'])
        self.assertEqual(research_db.list_chats('FIRST')[0]['title'], 'First question')
        research_db.record_turn('saved-chat', 'Follow-up', 'Another answer')
        self.assertEqual(research_db.list_chats()[0]['id'], 'saved-chat')
        self.assertEqual(research_db.list_chats()[0]['title'], 'First question')

    def test_automatic_reports_are_scoped_and_explicit_lookup_is_shared(self):
        a = research_db.new_thread()
        b = research_db.new_thread()
        own = research_db.save_report(a, 'Coastal erosion', 'Own finding', [])
        other = research_db.save_report(b, 'Coastal erosion', 'Other finding', [])
        config = {'configurable': {'report_thread_id': a}}
        found = search_research_reports.invoke({'query': 'coastal erosion'}, config=config)
        self.assertIn(own, found)
        self.assertNotIn(other, found)
        self.assertIn('Own finding', get_research_report.invoke({'report_id': own}, config=config))
        self.assertNotIn('Other finding', get_research_report.invoke({'report_id': other}, config=config))
        self.assertEqual(open_saved_report(other), 'Other finding')

    def test_switch_reload_approval_and_reset_keep_chat_state_separate(self):
        a = research_db.new_thread()
        graph = WorkspaceGraph()
        self.enterContext(patch('graph.graph', graph))
        self.enterContext(patch('main.graph', graph))
        app = AppTest.from_file('streamlit_app.py', default_timeout=30).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.query_params['chat'], a)
        self.assertEqual(app.sidebar.expander[-1].label, 'Workflow Guide')

        app.file_uploader[0].upload('invalid.txt', b'\xff').run()
        self.assertIn('UTF-8', app.error[0].value)
        app.file_uploader[0].upload('alpha.txt', b'Alpha-only evidence').run()
        self.assertIn('Ready to attach', app.text[-1].value)
        next(button for button in app.sidebar.button if button.label == 'New Chat').click().run()
        b = app.query_params['chat']
        self.assertNotEqual(a, b)
        self.assertFalse(any('alpha.txt' in item.value for item in app.text))
        app.file_uploader[0].upload('beta.md', b'# Beta-only evidence').run()
        app.chat_input[0].set_value('Beta question').run()
        self.assertFalse(app.exception)
        self.assertEqual(set(research_db.chat_documents(b)), {'beta.md'})

        app.sidebar.button(key=f'chat_{a}').click().run()
        self.assertIn('Ready to attach', app.text[-1].value)
        app.chat_input[0].set_value('Wait for approval').run()
        self.assertFalse(app.exception)
        self.assertEqual(graph.payloads[a]['document_chunks'][0]['text'], 'Alpha-only evidence')
        self.assertEqual(graph.payloads[a]['report_thread_id'], a)
        self.assertEqual(graph.payloads[a]['chat_history'], [])
        self.assertEqual(research_db.conversation_history(a), [])
        self.assertEqual(app.sidebar.button(key=f'chat_{a}').label, 'Wait for approval')
        self.assertEqual(research_db.list_chats()[0]['id'], a)

        app.sidebar.button(key=f'chat_{b}').click().run()
        app.chat_input[0].set_value('Beta follow-up').run()
        self.assertFalse(app.exception)
        self.assertEqual(graph.payloads[b]['document_chunks'][0]['text'], '# Beta-only evidence')
        self.assertEqual([turn['query'] for turn in graph.payloads[b]['chat_history']], ['Beta question'])

        reloaded = AppTest.from_file('streamlit_app.py', default_timeout=30)
        reloaded.query_params['chat'] = a
        reloaded.run()
        self.assertFalse(reloaded.exception)
        self.assertTrue(any('Tool approval required' in item.value for item in reloaded.warning))
        next(button for button in reloaded.button if button.label == 'Continue workflow').click().run()
        self.assertFalse(reloaded.exception)
        self.assertEqual(research_db.conversation_history(a)[0]['answer'], 'Answer to Wait for approval')
        self.assertIn('Paused for tool approval', research_db.conversation_history(a)[0]['trace'])
        self.assertEqual(len(research_db.conversation_history(b)), 2)

        reloaded.sidebar.text_input[0].set_value('beta').run()
        self.assertIn(f'chat_{b}', {button.key for button in reloaded.sidebar.button})
        self.assertNotIn(f'chat_{a}', {button.key for button in reloaded.sidebar.button})
        reloaded.sidebar.button(key=f'reset_{a}').click().run()
        reloaded.sidebar.button(key=f'confirm_reset_{a}').click().run()
        self.assertFalse(reloaded.exception)
        self.assertEqual(research_db.chat_documents(a), {})
        self.assertEqual(len(research_db.conversation_history(a)), 1)
        self.assertEqual(research_db.conversation_history(a, for_model=True), [])
        self.assertEqual(set(research_db.chat_documents(b)), {'beta.md'})

        reloaded.sidebar.button(key=f'chat_{b}').click().run()
        self.assertIn('beta.md · Attached', reloaded.text[-1].value)
        reloaded.button(key=f'remove_{b}_beta.md').click().run()
        self.assertEqual(set(research_db.chat_documents(b)), {'beta.md'})
        reloaded.chat_input[0].set_value('Continue without the document').run()
        self.assertFalse(reloaded.exception)
        self.assertEqual(research_db.chat_documents(b), {})
        self.assertEqual(graph.payloads[b]['document_chunks'], [])


if __name__ == '__main__':
    unittest.main()
