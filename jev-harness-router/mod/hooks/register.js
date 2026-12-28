// JEV gate mod. The hooks module has no Node APIs, so the gate (bin/claude-gate.ts) runs through $.process.run.
// Fail open: any problem passes the prompt through unchanged. Nothing here logs prompt text.
// Test hook: JEV_GATE_CMD="<command> [args]" replaces `<repoRoot>/node_modules/.bin/tsx <repoRoot>/bin/claude-gate.ts`
// (split on spaces; the JSON payload is appended as the last argument), so tests need no tsx.
const MARKER = '[JEV-WF]'
const NAME = 'jev-gate'
// shortcut: argv payload (not stdin; $.process.run has no documented stdin), so a prompt over ~128 KB fails open; `timeout` is GNU coreutils, missing on stock macOS (then it always fails open).
const TIMEOUT_S = '5'

// install.sh writes the checkout path to <config dir>/jev-router/repo-root, because an installed plugin may run from a copy.
// Without that file the checkout is two levels above this module (--plugin-dir runs).
async function repoRoot($) {
  const config = (await $.env.get('CLAUDE_CONFIG_DIR')) || (await $.env.get('HOME')) + '/.claude'
  try {
    const file = config.replace(/\/$/, '') + '/jev-router/repo-root'
    if (await $.fs.exists(file)) {
      const read = await $.fs.read(file)
      const line = String(typeof read === 'string' ? read : read?.text ?? '').trim().split('\n')[0]
      if (line) return line.replace(/\/$/, '')
    }
  } catch {
    // unreadable: use the location-derived root
  }
  return new URL('../..', import.meta.url).pathname.replace(/\/$/, '')
}

export function register(on) {
  on('prompt.submit', async ($, e, next) => {
    try {
      const text = e.text
      if (typeof text !== 'string' || e.command || text.trimStart().startsWith(MARKER)) return next(e)
      if (e.origin && e.origin.kind === 'plugin' && (!e.origin.name || e.origin.name === NAME)) return next(e)

      let argv
      const override = await $.env.get('JEV_GATE_CMD')
      if (override) {
        argv = override.split(' ').filter(Boolean)
      } else {
        const root = await repoRoot($)
        const tsx = root + '/node_modules/.bin/tsx'
        const script = root + '/bin/claude-gate.ts'
        if (!(await $.fs.exists(tsx)) || !(await $.fs.exists(script))) return next(e)
        argv = ['timeout', TIMEOUT_S, tsx, script]
      }
      let hasWorkflowTool // undefined (dropped from the JSON) when the list cannot be read
      try {
        hasWorkflowTool = (await $.tool.list()).some((t) => t.name === 'Workflow')
      } catch {
        // the gate then words the fallback as conditional
      }
      let sessionId, recent // left out when unreadable: the gate then behaves as without them
      try {
        sessionId = await $.session.id()
      } catch {}
      try {
        recent = (await $.session.messages({ last: 80 }))
          .filter((m) => m.text && m.text.trim())
          .slice(-8)
          .map((m) => ({ role: m.role, text: m.role === 'assistant' ? m.text.slice(-2000) : m.text.slice(0, 2000) }))
      } catch {}
      const attachments = e.attachments && e.attachments.map((a) => ({ type: a.type, mediaType: a.mediaType }))
      const payload = JSON.stringify({ hasWorkflowTool, sessionId, recent, attachments, prompt: text, origin: e.origin, command: e.command, hasAttachments: Boolean(e.attachments && e.attachments.length) })  // cwd: the gate process starts in the session's working directory
      const out = await $.process.run([...argv, payload])
      if (out.exitCode !== 0) return next(e)
      const result = JSON.parse(out.stdout.trim().split('\n').pop())
      if (result && result.action === 'workflow' && typeof result.text === 'string') {
        // the workers cannot see the prompt's attachments: save each where the request file names it
        for (const [i, path] of (result.attachmentFiles || []).entries()) {
          let base64 = ''
          let offset
          do {
            const part = await $.prompt.media({ id: e.attachments[i].id, ...(offset && { offset }) })
            if (!part || !part.base64) return next(e)
            base64 += part.base64
            offset = part.next
          } while (offset !== undefined)
          await $.fs.write(path, { base64 })
        }
        return next({ ...e, text: result.text })
      }
    } catch {
      // spawn error, timeout or parse error: the prompt goes through unchanged
    }
    return next(e)
  })
}
