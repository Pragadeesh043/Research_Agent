"""Local stdio MCP server with named operations over SQLite reports."""
import argparse
import json
from pathlib import Path
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from tools import research_db


def create_server(allow_save: bool = False):
    server = MCPServer('sqlite-research')

    @server.tool()
    def search_research_reports(query: Annotated[str, Field(min_length=1, max_length=4000)],
                                limit: Annotated[int, Field(ge=1, le=5)] = 3,
                                thread_id: str | None = None) -> str:
        """Search explicitly saved reports by topic and return excerpts and report IDs."""
        return json.dumps(research_db.search_reports(query, limit, thread_id=thread_id), ensure_ascii=False)

    @server.tool()
    def get_research_report(report_id: Annotated[str, Field(min_length=1, max_length=100)],
                            thread_id: str | None = None) -> str:
        """Retrieve a full saved report, including its source metadata, by ID."""
        return json.dumps(research_db.get_report(report_id, thread_id=thread_id), ensure_ascii=False)

    if allow_save:
        @server.tool()
        def save_research_report(
            thread_id: Annotated[str, Field(min_length=1, max_length=100)],
            topic: Annotated[str, Field(min_length=1, max_length=40_000)],
            report: Annotated[str, Field(min_length=1, max_length=100_000)],
            sources: Annotated[list[dict], Field(max_length=100)],
        ) -> str:
            """Store a report supplied by the host after explicit user approval to save."""
            report_id = research_db.save_report(thread_id, topic, report, sources)
            return json.dumps({'id': report_id})

    return server


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=research_db.DB_PATH)
    parser.add_argument('--allow-save', action='store_true')
    args = parser.parse_args()
    research_db.DB_PATH = args.db.resolve()
    create_server(allow_save=args.allow_save).run(transport='stdio')
