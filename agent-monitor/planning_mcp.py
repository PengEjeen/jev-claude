import argparse
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from planning_queue import plan_status as load_plan_status, save_plan

NEXT_STEPS = {
    'review-pending': 'Waiting for Opus review. Poll plan_status again in about 30 seconds.',
    'reviewing': 'Opus is reviewing. Poll plan_status again in about 30 seconds.',
    'reviewed': 'Approved by review. Implementation starts automatically; a human still approves any merge or deploy.',
    'needs-revision': 'Opus asked for changes. Revise the specification using the review text, then call submit_plan '
                      'with revises set to this plan ID.',
    'running': 'Implementation is running. Poll plan_status for the outcome.',
    'session_ended': 'Implementation finished. Report this to the user; a human reviews and approves the result.',
    'failed': 'The run failed. Tell the user; do not resubmit unless they ask.',
    'stopped': 'The run was stopped (daemon shutdown or interruption). Tell the user; do not resubmit unless they ask.',
}


def submit_guidance(plan):
    return {**plan, 'plan_id': plan['id'], 'next': 'Poll plan_status(plan_id) about every 30 seconds until the status changes. '
            'On needs-revision, revise the specification using the review and resubmit with revises=<this plan_id>. '
            'Resubmitting an unchanged specification just returns the existing plan, so change it.'}


def status_view(row):
    if not row:
        raise ValueError('Unknown plan ID.')
    return {'plan_id': row['id'], 'status': row['status'], 'verdict': row['verdict'] or '', 'review': row['review'] or '',
            'revises': row['revises'] or '', 'next': NEXT_STEPS.get(row['status'], 'No action needed.')}


def create_server(projects):
    server = FastMCP('JEV Planning', instructions=(
        'Use list_projects to resolve the destination. Submit the final implementation plan only '
        'when the user explicitly asks to hand it off. Include scope, constraints and acceptance criteria. '
        'Return the plan ID and queue status to the user. After submit_plan, poll plan_status; if the status '
        'is needs-revision, revise the specification using the review and resubmit with revises set.'
    ))

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def list_projects() -> list[str]:
        """List the configured local project aliases that accept plans."""
        return sorted(projects)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                            idempotentHint=True, openWorldHint=False))
    def submit_plan(project: str, title: str, specification: str, revises: str = '') -> dict[str, str]:
        """Queue a user-approved plan for automatic Opus review and implementation. Set revises to the plan ID being replaced."""
        if project not in projects:
            raise ValueError('Unknown project. Use list_projects to choose a configured alias.')
        return submit_guidance(save_plan(project, projects[project], title, specification,
                                         status='review-pending', revises=revises.strip() or None))

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def plan_status(plan_id: str) -> dict[str, str]:
        """Get a plan's status, review verdict (APPROVE/REVISE) and review text."""
        return status_view(load_plan_status(plan_id))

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
