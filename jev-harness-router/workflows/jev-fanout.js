export const meta = {
  name: 'jev-fanout',
  description: 'Run pieces in dependency order: independent ones in parallel, dependents after their predecessors, writers never on overlapping files',
  phases: [{ title: 'Run', detail: 'one agent per piece, in waves' }],
}

// args: {mode?: 'parallel'|'pipeline', reviewer?: boolean, pieces: [{id?, title, prompt, agentType?, model?, effort?,
//   readOnly?, files?, dependsOn?: string[], continueOnUnknown?}]}
// mode 'pipeline' = each piece also depends on the previous one; 'parallel' (default) adds no implicit deps.
const a = args || {}
const pieces = a.pieces
const MAX_WAVE = 16, MAX_INJECT = 2000, MAX_DEP = 600
if (a.mode != null && a.mode !== 'parallel' && a.mode !== 'pipeline') throw new Error("jev-fanout: args.mode must be 'parallel' or 'pipeline'")
if (!Array.isArray(pieces) || pieces.length === 0) throw new Error('jev-fanout: args.pieces must be a non-empty array')

const ps = pieces.map((p, i) => {
  if (!p || typeof p.title !== 'string' || typeof p.prompt !== 'string') throw new Error('jev-fanout: every piece needs a string title and prompt')
  // Workflow agents cannot ask the user, so an edit scope is required unless the piece only reads.
  if (!p.readOnly && !(Array.isArray(p.files) && p.files.length)) throw new Error(`jev-fanout: piece "${p.title}" needs files (the files it may edit) or readOnly: true`)
  // Overlap detection compares text, so only repo-relative, normalized paths are safe.
  for (const f of p.files || []) {
    const t = String(f).replace(/\\/g, '/')
    if (/^([/]|[A-Za-z]:)/.test(t) || t.split('/').includes('..')) throw new Error(`jev-fanout: piece "${p.id ?? `p${i + 1}`}" file "${f}" must be repo-relative without ".." (absolute and ".." paths are not allowed)`)
  }
  const deps = [...(p.dependsOn || [])]
  if (a.mode === 'pipeline' && i > 0) deps.push(pieces[i - 1].id ?? `p${i}`)
  return { ...p, id: p.id ?? `p${i + 1}`, deps: [...new Set(deps)], after: [] }
})
const byId = new Map()
for (const p of ps) {
  if (byId.has(p.id)) throw new Error(`jev-fanout: duplicate piece id "${p.id}"`)
  byId.set(p.id, p)
}
for (const p of ps) for (const d of p.deps) if (!byId.has(d)) throw new Error(`jev-fanout: piece "${p.id}" dependsOn unknown id "${d}"`)

const before = p => [...p.deps, ...p.after]
const reaches = (from, to, seen = new Set()) => { // does `from` (transitively) wait for `to`?
  if (from === to) return true
  if (seen.has(from)) return false
  seen.add(from)
  return before(byId.get(from)).some(d => reaches(d, to, seen))
}
// cycle check over dependsOn (Kahn)
{
  const left = new Set(ps.map(p => p.id))
  for (let moved = true; moved && left.size;) {
    moved = false
    for (const id of [...left]) if (byId.get(id).deps.every(d => !left.has(d))) { left.delete(id); moved = true }
  }
  if (left.size) throw new Error(`jev-fanout: dependsOn cycle among: ${[...left].join(', ')}`)
}

// File scopes compare by normalized path prefix; a glob counts as the directory before its first wildcard.
// shortcut: conservative (src/*.ts blocks all of src), upgrade only if real fanouts get over-serialized.
const norm = f => {
  let s = String(f).replace(/\\/g, '/').replace(/^(\.\/)+/, '').replace(/\/+/g, '/')
  const w = s.search(/[*?[{]/)
  if (w >= 0) s = s.slice(0, s.lastIndexOf('/', w) < 0 ? 0 : s.lastIndexOf('/', w))
  return s.replace(/\/+$/, '')
}
const overlap = (x, y) => x === y || x === '' || y === '' || x.startsWith(y + '/') || y.startsWith(x + '/')
const writers = ps.filter(p => !p.readOnly)
for (let j = 1; j < writers.length; j++) for (let i = 0; i < j; i++) {
  const e = writers[i], l = writers[j]
  if (!e.files.some(f => l.files.some(g => overlap(norm(f), norm(g))))) continue
  if (reaches(l.id, e.id) || reaches(e.id, l.id)) continue // already ordered
  l.after.push(e.id)
  ;(l.serializedBy ||= []).push(e.id)
}

const textOf = r => typeof r === 'string' ? r : r && typeof r === 'object'
  ? (['result', 'text', 'output'].map(k => r[k]).find(v => typeof v === 'string') ?? JSON.stringify(r)) : String(r)
// ok = non-empty text or ok:true; failed = nothing/error flag; unknown = we cannot tell.
const classify = r => {
  if (r == null) return 'failed'
  if (typeof r === 'string') return r.trim() ? 'ok' : 'failed'
  if (typeof r === 'object') {
    if (r.error || r.failed) return 'failed'
    if (r.ok === true || ['result', 'text', 'output'].some(k => typeof r[k] === 'string' && r[k].trim())) return 'ok'
  }
  return 'unknown'
}
const filesLine = t => (t.match(/^.*files changed.*$/im) || [''])[0].trim()
const brief = (r, n) => {
  const t = textOf(r)
  const h = (r && typeof r === 'object' && typeof r.handoff === 'string' && r.handoff) || (t.match(/Handoff:\s*([\s\S]*)$/i) || [])[1]
  return (h ? h.trim() : t.trim()).slice(0, n)
}

const state = new Map() // id -> {status, result, reason}
const inject = p => {
  let left = MAX_INJECT, out = ''
  for (const d of p.deps) {
    const s = state.get(d), t = textOf(s.result)
    const line = `- ${d} (${byId.get(d).title}): ${brief(s.result, MAX_DEP)}${filesLine(t) && !brief(s.result, MAX_DEP).includes(filesLine(t)) ? `\n  ${filesLine(t)}` : ''}\n`.slice(0, left)
    out += line
    left -= line.length
    if (left <= 0) break
  }
  return out ? `Facts from the steps you depend on (trimmed to ${MAX_INJECT} chars total; not their full output):\n${out}\n` : ''
}
const prompt = p =>
  inject(p) + p.prompt +
  (p.readOnly ? '\n\nRead-only: do not edit any file. Report what you found.' : `\n\nEdit only these files: ${p.files.join(', ')}. Report commands run, results, files changed.`)
const run = async p => {
  const o = { label: p.title, phase: 'Run', agentType: p.agentType || (p.readOnly ? 'jev-explorer' : 'jev-builder') }
  if (p.model) o.model = p.model
  if (p.effort) o.effort = p.effort
  try { return await agent(prompt(p), o) } catch (e) { return { error: String(e && e.message || e) } }
}

const pending = new Set(ps.map(p => p.id))
while (pending.size) {
  const ready = []
  for (const id of [...pending]) {
    const p = byId.get(id)
    if (!before(p).every(d => state.has(d))) continue
    const bad = p.deps.map(d => [d, state.get(d)]).find(([d, s]) => s.status === 'failed' || s.status === 'held' || (s.status === 'unknown' && !byId.get(d).continueOnUnknown))
    if (bad) {
      state.set(id, { status: 'held', reason: bad[1].status === 'unknown' ? 'held: dependency unknown' : `held: dependency ${bad[0]} ${bad[1].status}` })
      pending.delete(id)
      log(`jev-fanout: held "${id}" (${state.get(id).reason})`)
    } else ready.push(p)
  }
  // held pieces may release scheduling waiters, so loop again before declaring a stall
  if (!ready.length) { if (pending.size && ![...pending].some(id => before(byId.get(id)).every(d => state.has(d)))) throw new Error('jev-fanout: scheduler stalled'); continue }
  for (let i = 0; i < ready.length; i += MAX_WAVE) {
    const wave = ready.slice(i, i + MAX_WAVE)
    const res = await parallel(wave.map(p => () => run(p)))
    wave.forEach((p, j) => {
      const status = classify(res[j])
      state.set(p.id, { status, result: res[j], reason: status === 'failed' ? (res[j] && res[j].error) || 'no result' : status === 'unknown' ? 'result carries no success signal' : undefined })
      pending.delete(p.id)
    })
  }
}

const out = ps.map(p => {
  const s = state.get(p.id)
  const r = { id: p.id, title: p.title, status: s.status }
  if (s.result != null) r.result = textOf(s.result).slice(0, MAX_DEP)
  if (s.reason) r.reason = s.reason
  if (p.serializedBy) r.serializedBy = p.serializedBy
  return r
})
if (a.reviewer) {
  const summary = out.map(o => ({ id: o.id, status: o.status, files: filesLine(textOf(state.get(o.id).result ?? '')), result: (o.result || o.reason || '').split('\n')[0].slice(0, 160) }))
  let rr, reason
  try { rr = await agent(`Review this summary of finished steps; use Read/Grep on the named files as needed, do not re-run tests that were already reported. List Must-fix issues only:\n${JSON.stringify(summary)}`, { label: 'review', phase: 'Run', agentType: 'jev-reviewer' }) } catch (e) { rr = { error: String(e && e.message || e) } }
  const status = classify(rr)
  if (status === 'failed') reason = (rr && rr.error) || 'no result'
  else if (status === 'unknown') reason = 'result carries no success signal'
  out.push({ id: 'review', title: 'review', status, ...(status === 'failed' ? {} : { result: rr }), ...(reason ? { reason } : {}) })
}
return out
