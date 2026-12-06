import argparse
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from planning_queue import save_plan


def create_server(projects):
    server = FastMCP('JEV Planning', instructions=(
        'Use list_projects to resolve the destination. Submit the final implementation plan only '
        'when the user explicitly asks to hand it off. Include scope, constraints and acceptance criteria. '
        'Return the plan ID and queue status to the user.'
    ))

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def list_projects() -> list[str]:
        """List the configured local project aliases that accept plans."""
        return sorted(projects)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                            idempotentHint=True, openWorldHint=False))
    def submit_plan(project: str, title: str, specification: str) -> dict[str, str]:
        """Send a user-approved implementation plan to the selected project's work queue."""
        if project not in projects:
            raise ValueError('Unknown project. Use list_projects to choose a configured alias.')
        return save_plan(project, projects[project], title, specification, status='review-pending')

    return server


def main():
    parser = argparse.ArgumentParser(description='JEV Planning MCP server for Secure MCP Tunnel')
    parser.add_argument('--project', action='append', required=True, metavar='ALIAS=PATH')
    args = parser.parse_args()
    projects = {}
    for value in args.project:
        alias, separator, location = value.partition('=')
        location = Path(location).expanduser().resolve() if location else None
        if not separator or not alias.strip() or alias != alias.strip() or alias in projects or not location or not location.is_dir():
            parser.error('--project must use a unique ALIAS and an existing directory: ALIAS=PATH')
        projects[alias] = str(location)
    create_server(projects).run()


if __name__ == '__main__':
    main()
