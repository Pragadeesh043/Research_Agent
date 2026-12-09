"""Durable SQLite research reports and full-text lookup."""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / 'research.sqlite3'
# LEGACY_PATH = ROOT / 'research_notes.jsonl'


def connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA journal_mode=WAL')
    connection.execute('''CREATE TABLE IF NOT EXISTS reports (
        id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, topic TEXT NOT NULL,
        report TEXT NOT NULL, sources_json TEXT NOT NULL, created_at TEXT NOT NULL,
        legacy_key TEXT UNIQUE)''')
    connection.execute('''CREATE VIRTUAL TABLE IF NOT EXISTS reports_fts
        USING fts5(topic, report, content='reports', content_rowid='rowid')''')
    connection.execute('''CREATE TABLE IF NOT EXISTS sessions (
        id TEXT PRIMARY KEY, created_at TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 0)''')
    connection.execute('''CREATE TABLE IF NOT EXISTS turns (
        id INTEGER PRIMARY KEY AUTOINCREMENT, thread_id TEXT NOT NULL,
        query TEXT NOT NULL, answer TEXT NOT NULL, created_at TEXT NOT NULL)''')
    connection.execute('''CREATE TABLE IF NOT EXISTS turn_traces (
        turn_id INTEGER PRIMARY KEY, events_json TEXT NOT NULL)''')
    connection.execute('''CREATE TABLE IF NOT EXISTS context_boundaries (
        thread_id TEXT PRIMARY KEY, after_turn_id INTEGER NOT NULL)''')
    connection.executescript('''CREATE TRIGGER IF NOT EXISTS reports_ai AFTER INSERT ON reports BEGIN
        INSERT INTO reports_fts(rowid, topic, report) VALUES (new.rowid, new.topic, new.report);
    END;
    CREATE TRIGGER IF NOT EXISTS reports_ad AFTER DELETE ON reports BEGIN
        INSERT INTO reports_fts(reports_fts, rowid, topic, report) VALUES ('delete', old.rowid, old.topic, old.report);
    END;''')
    connection.commit()
    return connection


def active_thread() -> str:
    with connect() as db:
        row = db.execute('SELECT id FROM sessions WHERE active = 1 ORDER BY created_at DESC LIMIT 1').fetchone()
    return row['id'] if row else new_thread()


def new_thread() -> str:
    thread_id = str(uuid4())
    with connect() as db:
        db.execute('UPDATE sessions SET active = 0')
        db.execute('INSERT INTO sessions (id, created_at, active) VALUES (?, ?, 1)',
                   (thread_id, datetime.now(timezone.utc).isoformat()))
    return thread_id


def record_turn(thread_id: str, query: str, answer: str, trace: list[str] | None = None) -> None:
    with connect() as db:
        cursor = db.execute('INSERT INTO turns (thread_id, query, answer, created_at) VALUES (?, ?, ?, ?)',
                   (thread_id, query, answer, datetime.now(timezone.utc).isoformat()))
        if trace:
            db.execute('INSERT INTO turn_traces VALUES (?, ?)', (cursor.lastrowid, json.dumps(trace[-100:])))


def reset_context_boundary(thread_id: str) -> None:
    with connect() as db:
        db.execute('''INSERT INTO context_boundaries(thread_id, after_turn_id)
            VALUES (?, (SELECT COALESCE(MAX(id), 0) FROM turns WHERE thread_id = ?))
            ON CONFLICT(thread_id) DO UPDATE SET after_turn_id = excluded.after_turn_id''',
                   (thread_id, thread_id))


def conversation_history(thread_id: str, limit: int = 10, *, for_model: bool = False) -> list[dict]:
    with connect() as db:
        rows = db.execute('''SELECT query, answer, created_at, events_json FROM turns
            LEFT JOIN turn_traces ON turn_traces.turn_id = turns.id
            WHERE turns.thread_id = ? AND (? = 0 OR turns.id > COALESCE(
                (SELECT after_turn_id FROM context_boundaries WHERE thread_id = ?), 0))
            ORDER BY turns.id DESC LIMIT ?''', (thread_id, for_model, thread_id, limit)).fetchall()
    result = []
    for row in reversed(rows):
        turn = dict(row)
        trace = turn.pop('events_json')
        if trace:
            turn['trace'] = json.loads(trace)
        result.append(turn)
    return result


# def migrate_legacy() -> int:
#     """Import the old ledger once, preserving it unchanged as a backup."""
#     if not LEGACY_PATH.exists():
#         return 0
#     imported = 0
#     with connect() as db, LEGACY_PATH.open(encoding='utf-8') as file:
#         for number, line in enumerate(file, 1):
#             try:
#                 item = json.loads(line)
#                 if not isinstance(item, dict):
#                     continue
#             except ValueError:
#                 continue
#             cursor = db.execute('''INSERT OR IGNORE INTO reports
#                 (id, thread_id, topic, report, sources_json, created_at, legacy_key)
#                 VALUES (?, ?, ?, ?, ?, ?, ?)''',
#                 (str(uuid4()), 'legacy', str(item.get('topic', '')),
#                  str(item.get('finding', '')), json.dumps(item.get('sources') or
#                  [{'url': url} for url in item.get('source_urls', [])]),
#                  str(item.get('timestamp') or datetime.now(timezone.utc).isoformat()),
#                  f'jsonl:{number}'))
#             imported += cursor.rowcount
#     return imported

def save_report(thread_id: str, topic: str, report: str, sources: list[dict]) -> str:
    if not thread_id or not topic.strip() or not report.strip():
        raise ValueError('A thread, topic, and nonempty report are required')
    if len(report) > 100_000 or len(sources) > 100:
        raise ValueError('Research report exceeds storage limits')
    report_id = str(uuid4())
    with connect() as db:
        db.execute('''INSERT INTO reports (id, thread_id, topic, report, sources_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)''', (report_id, thread_id, topic, report,
            json.dumps(sources, ensure_ascii=False), datetime.now(timezone.utc).isoformat()))
    return report_id


def search_reports(query: str, limit: int = 3) -> list[dict]:
    from tools.evidence_selection import terms
    words = sorted(terms(query))[:8]
    if not words:
        return []
    expression = ' OR '.join(f'"{word}"' for word in words)
    with connect() as db:
        rows = db.execute('''SELECT r.id, r.thread_id, r.topic, r.report,
            r.sources_json, r.created_at FROM reports_fts f
            JOIN reports r ON r.rowid = f.rowid WHERE reports_fts MATCH ?
            ORDER BY bm25(reports_fts) LIMIT ?''', (expression, max(1, min(limit * 4, 20)))).fetchall()
    results = []
    query_terms = set(words)
    for row in rows:
        topic_terms = terms(row['topic'])
        if len(query_terms & topic_terms) < (1 if len(query_terms) == 1 else 2):
            continue
        results.append({'id': row['id'], 'topic': row['topic'],
                        'finding': row['report'][:900], 'sources': json.loads(row['sources_json'])[:5],
                        'timestamp': row['created_at']})
        if len(results) >= limit:
            break
    return results


def get_report(report_id: str) -> dict | None:
    with connect() as db:
        row = db.execute(
            'SELECT id, thread_id, topic, report, sources_json, created_at FROM reports WHERE id = ?',
            (report_id,),
        ).fetchone()
    if row is None:
        return None
    report = dict(row)
    report['sources'] = json.loads(report.pop('sources_json'))
    return report
