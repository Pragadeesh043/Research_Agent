"""Read-only filesystem MCP bridge confined to the project research folder."""
import asyncio
import os
import shlex
from pathlib import Path

from langchain_core.tools import tool
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

RESEARCH_DIR = Path(__file__).resolve().parents[1] / 'research_files'
ALLOWED_TOOLS = {'list_directory', 'read_text_file', 'search_files'}


def _server_parameters() -> StdioServerParameters:
    RESEARCH_DIR.mkdir(exist_ok=True)
    command = shlex.split(os.getenv('MCP_FILESYSTEM_COMMAND', 'npx -y @modelcontextprotocol/server-filesystem'), posix=False)
    if not command:
        raise ValueError('MCP_FILESYSTEM_COMMAND is empty')
    return StdioServerParameters(command=command[0],
                                 args=[*command[1:], '--read-only', str(RESEARCH_DIR.resolve())])


def _safe_path(relative_path: str) -> str:
    root = RESEARCH_DIR.resolve()
    target = (root / relative_path).resolve()
    if not target.is_relative_to(root):
        raise ValueError('Path is outside the research folder')
    return str(target)


async def _request(name: str, arguments: dict | None = None) -> str:
    if name not in ALLOWED_TOOLS:
        raise ValueError(f'MCP tool is not approved: {name}')
    async with stdio_client(_server_parameters()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            discovered = {item.name for item in (await session.list_tools()).tools}
            if name not in discovered:
                raise RuntimeError(f'MCP server did not expose {name}')
            response = await session.call_tool(name, arguments or {})
            if response.is_error:
                raise RuntimeError(str(response.content))
            return '\n'.join(str(getattr(item, 'text', item)) for item in response.content)[:6000]


def call_mcp(name: str, arguments: dict | None = None) -> str:
    try:
        return asyncio.run(asyncio.wait_for(_request(name, arguments), timeout=30))
    except Exception as exc:
        return f'MCP tool failed: {exc}'


async def _discover() -> list[str]:
    async with stdio_client(_server_parameters()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            return sorted(item.name for item in (await session.list_tools()).tools
                          if item.name in ALLOWED_TOOLS)


def discover_mcp_tools() -> list[str]:
    try:
        return asyncio.run(asyncio.wait_for(_discover(), timeout=20))
    except Exception as exc:
        print(f'[MCP] Unavailable: {exc}', flush=True)
        return []


@tool
def list_research_files() -> str:
    """List files in the dedicated read-only research folder through MCP."""
    return call_mcp('list_directory', {'path': str(RESEARCH_DIR.resolve())})


@tool
def read_research_file(relative_path: str) -> str:
    """Read one UTF-8 file under the research folder through MCP; path is relative."""
    return call_mcp('read_text_file', {'path': _safe_path(relative_path)})


@tool
def search_research_files(pattern: str) -> str:
    """Find filenames in the research folder through MCP."""
    if not pattern or len(pattern) > 100:
        return 'Provide a short filename pattern.'
    return call_mcp('search_files', {'path': str(RESEARCH_DIR.resolve()), 'pattern': pattern})
