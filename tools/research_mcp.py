"""Host-side bridge to the SQLite research MCP server."""
import asyncio
import json
import sys
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from tools import research_db

READ_TOOLS = frozenset({'search_research_reports', 'get_research_report'})
class ResearchMCPError(RuntimeError):
    """The research server could not complete the operation."""

async def _request(name: str, arguments: dict | None = None, *, allow_save: bool = False):
    args = ['-m', 'tools.research_mcp_server', '--db', str(research_db.DB_PATH.resolve())]
    if allow_save:
        args.append('--allow-save')
    params = StdioServerParameters(command=sys.executable, args=args, cwd=research_db.ROOT)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            if name == 'discover':
                return sorted(READ_TOOLS & {item.name for item in (await session.list_tools()).tools})
            result = await session.call_tool(name, arguments or {})
            if result.is_error:
                raise ResearchMCPError('The research server rejected the operation.')
            text = ''.join(item.text for item in result.content if item.type == 'text')
            return json.loads(text)


def _call(name: str, arguments: dict | None = None, *, allow_save: bool = False):
    try:
        return asyncio.run(asyncio.wait_for(_request(name, arguments, allow_save=allow_save), timeout=30))
    except Exception as exc:
        raise ResearchMCPError(f'Research storage is unavailable or the operation failed ({type(exc).__name__}).') from exc

def discover_mcp_tools() -> list[str]:
    try:
        return _call('discover')
    except ResearchMCPError:
        return []

def report_tool_config(state: dict, config: RunnableConfig) -> RunnableConfig:
    """Carry host-provided report scope through the tool call, outside its input schema."""
    return {**config, 'configurable': {
        **config.get('configurable', {}),
        'report_thread_id': state.get('report_thread_id') or config.get('configurable', {}).get('report_thread_id'),
    }}


@tool
def search_research_reports(query: str, config: RunnableConfig, limit: int = 3) -> str:
    """Search SQLite report excerpts via MCP. Returns IDs and dated findings."""
    reports = _call('search_research_reports', {
        'query': query[:4000], 'limit': max(1, min(limit, 5)),
        'thread_id': config.get('configurable', {}).get('report_thread_id'),
    })
    return json.dumps(reports, ensure_ascii=False)


@tool
def get_research_report(report_id: str, config: RunnableConfig) -> str:
    """Read a saved report and its sources via MCP using an ID from report search."""
    report = _call('get_research_report', {
        'report_id': report_id.strip(),
        'thread_id': config.get('configurable', {}).get('report_thread_id'),
    })
    if report is None:
        return 'No saved research report has that ID.'
    return json.dumps(report, ensure_ascii=False)


<<<<<<< HEAD
=======
def fetch_saved_report(report_id: str, *, thread_id: str | None = None) -> dict | None:
    return _call('get_research_report', {'report_id': report_id.strip(), 'thread_id': thread_id})


>>>>>>> master
def open_saved_report(report_id: str) -> str:
    """Return the saved text intact for an explicit user lookup by ID."""
    if not report_id.strip():
        return 'Use /report followed by a saved report ID.'
    try:
<<<<<<< HEAD
        report = _call('get_research_report', {'report_id': report_id.strip()})
=======
        report = fetch_saved_report(report_id)
>>>>>>> master
    except ResearchMCPError as exc:
        return str(exc)
    if report is None:
        return 'No saved research report has that ID.'
    return report['report']


def save_research_report(thread_id: str, topic: str, report: str, sources: list[dict]) -> str:
    """Host-only write path. Call after checking that the user explicitly requested a save."""
    result = _call('save_research_report', {
        'thread_id': thread_id, 'topic': topic, 'report': report, 'sources': sources,
    }, allow_save=True)
    return result['id']
