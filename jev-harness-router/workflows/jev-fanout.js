export const meta = {
  name: 'jev-fanout',
  description: 'Run independent pieces in parallel, or dependent pieces in order, one jev-builder each',
  phases: [{ title: 'Run', detail: 'one agent per piece' }],
}

const a = args || {}
const pieces = a.pieces
if (a.mode !== 'parallel' && a.mode !== 'pipeline') throw new Error("jev-fanout: args.mode must be 'parallel' or 'pipeline'")
if (!Array.isArray(pieces) || pieces.length === 0) throw new Error('jev-fanout: args.pieces must be a non-empty array')
for (const p of pieces) {
  if (!p || typeof p.title !== 'string' || typeof p.prompt !== 'string') throw new Error('jev-fanout: every piece needs a string title and prompt')
  // Workflow agents cannot ask the user, so an edit scope is required unless the piece only reads.
  if (!p.readOnly && !(Array.isArray(p.files) && p.files.length)) throw new Error(`jev-fanout: piece "${p.title}" needs files (the files it may edit) or readOnly: true`)
}

const prompt = (p, before) =>
  (before ? `Result of the previous step:\n${before}\n\n` : '') +
  p.prompt +
  (p.readOnly ? '\n\nRead-only: do not edit any file. Report what you found.' : `\n\nEdit only these files: ${p.files.join(', ')}. Report commands run, results, files changed.`)
const run = (p, before) => agent(prompt(p, before), {
  label: p.title, phase: 'Run', agentType: p.agentType || 'jev-builder', model: p.model, effort: p.effort,
})

const out = []
if (a.mode === 'pipeline') {
  let last = ''
  for (const p of pieces) {
    last = await run(p, last)
    out.push({ title: p.title, result: last })
    if (last == null) { log(`jev-fanout: stopped after "${p.title}" (no result)`); break }
  }
} else {
  // agent() queues beyond 16 at a time; chunking keeps one failing wave visible in the log.
  for (let i = 0; i < pieces.length; i += 16) {
    const wave = pieces.slice(i, i + 16)
    const res = await parallel(wave.map(p => () => run(p)))
    wave.forEach((p, j) => out.push({ title: p.title, result: res[j] }))
  }
}
if (a.reviewer) {
  out.push({ title: 'review', result: await agent(`Review these results; list Must-fix issues only:\n${JSON.stringify(out)}`, { label: 'review', phase: 'Run', agentType: 'jev-reviewer' }) })
}
return out
