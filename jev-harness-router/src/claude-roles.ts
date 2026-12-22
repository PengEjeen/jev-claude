// Pure (no Node imports): bundled into the Workflow script as well as used by the hooks.
// Old names of renamed agents: install.sh keeps a customised one, so hooks must treat it as its new name.
const RENAMED: Record<string, string> = { "jev-haiku": "jev-explorer", "jev-sonnet": "jev-builder", "jev-opus": "jev-architect" };
export const roleOf = (agent: string) => RENAMED[agent] ?? agent;
