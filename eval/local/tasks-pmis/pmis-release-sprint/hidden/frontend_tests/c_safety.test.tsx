// Frontend ticket C: safety corrective action tracking (5 pts). Runs against the real backend started by globalSetup.
import { beforeAll, describe, expect, it } from 'vitest'
import { fireEvent } from '@testing-library/react'
import { apiAs, baseData, hasText, norm, openAs, optionTexts, pick, screen, seeText, seed, settle, user, waitFor, within } from './support'

const P = baseData.projects.Apollo.id
const Q = baseData.projects.Borealis.id
const uid = (n: string) => seed.users[n]
const tag = 'Zq' + Math.random().toString(36).slice(2, 7)
const ymd = (offset: number) => {
  const d = new Date()
  d.setUTCDate(d.getUTCDate() + offset)
  return d.toISOString().slice(0, 10)
}
const PAST = ymd(-3)
const FUTURE = ymd(20)
const word = (text: string, w: string) => new RegExp('(^|[^\\w])' + w + '($|[^\\w])').test(text)

type F = { id: number; number: string; description: string }
const F: Record<string, F> = {}

async function mkFinding(key: string, inspectionId: number) {
  const a = await apiAs('alice')
  const r = await a.post(`/api/projects/${P}/findings`, { inspection_id: inspectionId, description: `${tag} ${key} item`, severity: 'medium' })
  expect(r.status).toBe(201)
  F[key] = { id: r.json.id, number: r.json.number, description: r.json.description }
}
const assign = async (key: string, who: string, due: string) => {
  const a = await apiAs('alice')
  const r = await a.put(`/api/projects/${P}/findings/${F[key].id}/action`, { assignee_id: uid(who), due_date: due })
  expect(r.status).toBe(200)
}
const setStatus = async (who: string, key: string, status: string, note = '') => {
  const a = await apiAs(who)
  const r = await a.post(`/api/projects/${P}/findings/${F[key].id}/action/status`, { status, note })
  expect(r.status).toBe(200)
}
const actions = async (qs = '', pid = P) => (await (await apiAs('alice')).get(`/api/projects/${pid}/corrective-actions${qs}`)).json as any[]
const summary = async () => (await (await apiAs('alice')).get(`/api/projects/${P}/corrective-actions/summary`)).json
const actionOf = async (key: string) => (await actions()).find((a) => a.finding_id === F[key].id)

beforeAll(async () => {
  const a = await apiAs('alice')
  const ins = (await a.get(`/api/projects/${P}/inspections`)).json[0].id
  for (const k of ['fresh', 'overdue', 'future', 'start', 'complete', 'stale', 'reassign', 'done', 'inprog']) await mkFinding(k, ins)
  await assign('overdue', 'bob', PAST)
  await assign('future', 'carol', FUTURE)
  await assign('start', 'bob', FUTURE)
  await assign('complete', 'bob', FUTURE)
  await assign('stale', 'bob', FUTURE)
  await assign('reassign', 'bob', FUTURE)
  await assign('done', 'dave', PAST)
  await setStatus('dave', 'done', 'done', 'Fixed by dave')
  await assign('inprog', 'carol', FUTURE)
  await setStatus('carol', 'inprog', 'in_progress')
}, 90000)

const FINDING = (k: string) => `/projects/${P}/safety/findings/${F[k].id}`
const BOARD = `/projects/${P}/safety/actions`
const btn = (name: string) => screen.queryByRole('button', { name }) as HTMLButtonElement | null
const enabled = (name: string) => {
  const b = btn(name)
  return b !== null && !b.disabled
}
const statusText = () => norm(screen.getByTestId('action-status').textContent)
const historyItems = () => screen.queryAllByTestId('history-item')
async function pickUser(select: HTMLElement, username: string) {
  const opts = within(select).getAllByRole('option') as HTMLOptionElement[]
  const o = opts.find((x) => x.value === String(uid(username))) ?? opts.find((x) => norm(x.textContent).toLowerCase().includes(username))
  if (!o) throw new Error('no assignee option for ' + username)
  await user().selectOptions(select, o)
}
async function openFinding(who: string, key: string) {
  const s = await openAs(who, FINDING(key))
  await waitFor(() => expect(screen.getByLabelText('Assignee')).toBeInTheDocument(), { timeout: 10000 })
  return s
}
// buttons may enable a moment after the status text (e.g. once the current user has loaded)
async function waitEnabled(...names: string[]) {
  await waitFor(() => { for (const n of names) expect(enabled(n), n).toBe(true) }, { timeout: 10000 })
}
async function waitStatus(text: string) {
  await waitFor(() => expect(word(statusText(), text)).toBe(true), { timeout: 10000 })
}
// text of a row with its cells separated by a space (a plain table concatenates cell texts without separator)
const rtext = (r: Element) => norm(Array.from(r.children).map((c) => c.textContent).join(' '))
const rowsNow = () => screen.queryAllByTestId('action-row')
async function openBoard(who: string, pid = P, tweak?: (s: any) => void) {
  return openAs(who, `/projects/${pid}/safety/actions`, tweak)
}
async function boardReady() {
  await waitFor(() => expect(rowsNow().length).toBeGreaterThan(0), { timeout: 10000 })
}
const rowFor = (k: string) => rowsNow().find((r) => rtext(r).includes(F[k].number))!

describe('finding page action panel', () => {
  it('shows panel controls; manager can assign, member cannot', async () => {
    const s = await openFinding('alice', 'fresh')
    expect(screen.getByLabelText('Due date')).toBeInTheDocument()
    await waitEnabled('Assign')
    expect(enabled('Assign')).toBe(true)
    const sel = screen.getByLabelText('Assignee')
    const values = within(sel).getAllByRole('option').map((o) => (o as HTMLOptionElement).value)
    for (const m of ['alice', 'bob', 'carol', 'dave']) expect(values, m).toContain(String(uid(m)))
    expect(values).not.toContain(String(uid('erin')))
    await settle(s)
    expect(enabled('Start')).toBe(false)
    expect(enabled('Complete')).toBe(false)
  })

  it('a plain member sees Assign disabled', async () => {
    const s = await openFinding('bob', 'fresh')
    await settle(s)
    expect(btn('Assign')).not.toBeNull()
    expect(btn('Assign')!.disabled).toBe(true)
  })

  it('manager assigns through the UI: action is saved, status Open and one history item', async () => {
    const s = await openFinding('alice', 'fresh')
    await pickUser(screen.getByLabelText('Assignee'), 'dave')
    fireEvent.change(screen.getByLabelText('Due date'), { target: { value: FUTURE } })
    await waitEnabled('Assign')
    await user().click(btn('Assign')!)
    await waitStatus('Open')
    await waitFor(() => expect(historyItems()).toHaveLength(1), { timeout: 10000 })
    const a = await actionOf('fresh')
    expect(a.assignee.username).toBe('dave')
    expect(a.due_date).toBe(FUTURE)
    expect(a.status).toBe('open')
    const put = s.calls('PUT', /findings\/\d+\/action$/)
    expect(put.length).toBe(1)
    expect(put[0].body).toMatchObject({ assignee_id: uid('dave'), due_date: FUTURE })
  })

  it('manager reassigns an existing action and the history shows the reassignment', async () => {
    await openFinding('alice', 'reassign')
    await waitStatus('Open')
    await waitFor(() => expect(historyItems()).toHaveLength(1), { timeout: 10000 })
    await pickUser(screen.getByLabelText('Assignee'), 'carol')
    fireEvent.change(screen.getByLabelText('Due date'), { target: { value: ymd(30) } })
    await waitEnabled('Assign')
    await user().click(btn('Assign')!)
    await waitFor(() => expect(historyItems()).toHaveLength(2), { timeout: 10000 })
    expect(historyItems().some((h) => norm(h.textContent).includes('reassigned to carol'))).toBe(true)
    expect((await actionOf('reassign')).assignee.username).toBe('carol')
  })

  it('assignee starts the action; Start then disables and Complete stays available', async () => {
    const s = await openFinding('bob', 'start')
    await waitStatus('Open')
    await waitEnabled('Start', 'Complete')
    expect(enabled('Start')).toBe(true)
    expect(enabled('Complete')).toBe(true)
    await user().click(btn('Start')!)
    await waitStatus('In progress')
    await waitFor(() => expect(historyItems()).toHaveLength(2), { timeout: 10000 })
    await settle(s)
    expect(enabled('Start')).toBe(false)
    expect((await actionOf('start')).status).toBe('in_progress')
  })

  it('another member cannot Start, Complete or Assign', async () => {
    const s = await openFinding('dave', 'complete')
    await waitStatus('Open')
    await settle(s)
    expect(enabled('Start')).toBe(false)
    expect(enabled('Complete')).toBe(false)
    expect(btn('Assign')!.disabled).toBe(true)
  })

  it('manager who is not the assignee may Start and Complete', async () => {
    await openFinding('alice', 'future')
    await waitStatus('Open')
    await waitEnabled('Start', 'Complete')
    expect(enabled('Start')).toBe(true)
    expect(enabled('Complete')).toBe(true)
  })

  it('an in-progress action offers Complete but not Start', async () => {
    const s = await openFinding('carol', 'inprog')
    await waitStatus('In progress')
    await waitEnabled('Complete')
    await settle(s)
    expect(enabled('Start')).toBe(false)
    expect(enabled('Complete')).toBe(true)
  })

  it('Complete with an empty note shows "Note is required" and sends nothing', async () => {
    const s = await openFinding('bob', 'complete')
    await waitStatus('Open')
    expect(screen.getByLabelText('Completion note')).toBeInTheDocument()
    await waitEnabled('Complete')
    await user().click(btn('Complete')!)
    await seeText('Note is required')
    expect(s.calls('POST', /action\/status/)).toHaveLength(0)
    expect((await actionOf('complete')).status).toBe('open')
    // whitespace only is also empty
    await user().type(screen.getByLabelText('Completion note'), '   ')
    await user().click(btn('Complete')!)
    expect(s.calls('POST', /action\/status/)).toHaveLength(0)
  })

  it('Complete with a note finishes the action: Done, note stored, history item added, buttons disabled', async () => {
    const s = await openFinding('bob', 'complete')
    await waitStatus('Open')
    await user().type(screen.getByLabelText('Completion note'), 'Guardrail installed')
    await waitEnabled('Complete')
    await user().click(btn('Complete')!)
    await waitStatus('Done')
    await waitFor(() => expect(historyItems()).toHaveLength(2), { timeout: 10000 })
    expect(historyItems().some((h) => norm(h.textContent).includes('Guardrail installed'))).toBe(true)
    const a = await actionOf('complete')
    expect(a.status).toBe('done')
    expect(a.completion_note).toBe('Guardrail installed')
    expect(a.completed_at).not.toBeNull()
    expect(s.calls('POST', /action\/status/)[0].body).toMatchObject({ status: 'done', note: 'Guardrail installed' })
    await settle(s)
    expect(enabled('Start')).toBe(false)
    expect(enabled('Complete')).toBe(false)
  })

  it('a finished action opened later shows Done and its full history', async () => {
    const s = await openFinding('carol', 'done')
    await waitStatus('Done')
    await waitFor(() => expect(historyItems()).toHaveLength(2), { timeout: 10000 })
    await settle(s)
    expect(enabled('Start')).toBe(false)
    expect(enabled('Complete')).toBe(false)
  })

  it('a finding without action shows no Start or Complete availability to a member', async () => {
    const a = await apiAs('alice')
    const list = (await a.get(`/api/projects/${P}/findings`)).json as any[]
    const base = list.find((f) => !f.description.startsWith(tag))!
    const s = await openAs('bob', `/projects/${P}/safety/findings/${base.id}`)
    await waitFor(() => expect(screen.getByLabelText('Assignee')).toBeInTheDocument(), { timeout: 10000 })
    await settle(s)
    expect(enabled('Start')).toBe(false)
    expect(enabled('Complete')).toBe(false)
    expect(historyItems()).toHaveLength(0)
  })

  it('shows the server detail in an alert when the action changed meanwhile (409)', async () => {
    await openFinding('bob', 'stale')
    await waitStatus('Open')
    await waitEnabled('Start')
    await setStatus('alice', 'stale', 'done', 'closed elsewhere')
    expect(enabled('Start')).toBe(true) // the page still shows the old state
    await user().click(btn('Start')!)
    await waitFor(() => expect(screen.getByRole('alert')).toBeInTheDocument(), { timeout: 10000 })
    expect(norm(screen.getByRole('alert').textContent).length).toBeGreaterThan(0)
    expect((await actionOf('stale')).status).toBe('done')
  })
})

describe('tracking board', () => {
  it('lists actions with counts matching the server summary', async () => {
    await openBoard('bob')
    await boardReady()
    const s = await summary()
    await waitFor(() => {
      for (const k of ['total', 'open', 'in_progress', 'done', 'overdue'])
        expect(norm(screen.getByTestId('count-' + k).textContent), k).toBe(String(s[k]))
    }, { timeout: 10000 })
    expect(s.total).toBeGreaterThanOrEqual(8)
    expect(rowsNow()).toHaveLength((await actions()).length)
  })

  it('rows show finding number, description, assignee, due date, status and the Overdue marker only when overdue', async () => {
    await openBoard('carol')
    await boardReady()
    const od = rtext(rowFor('overdue'))
    expect(od).toContain(F.overdue.number)
    expect(od).toContain(F.overdue.description)
    expect(od).toContain(PAST)
    expect(od.toLowerCase()).toContain('bob')
    expect(word(od, 'Open')).toBe(true)
    expect(word(od, 'Overdue')).toBe(true)
    const fut = rtext(rowFor('future'))
    expect(fut).toContain(FUTURE)
    expect(word(fut, 'Overdue')).toBe(false)
    const dn = rtext(rowFor('done'))
    expect(word(dn, 'Done')).toBe(true)
    expect(word(dn, 'Overdue')).toBe(false) // finished late, not overdue
    expect(word(rtext(rowFor('inprog')), 'In progress')).toBe(true)
  })

  it('rows follow the due date order of the API', async () => {
    await openBoard('bob')
    await boardReady()
    const api = await actions()
    await waitFor(() => expect(rowsNow()).toHaveLength(api.length), { timeout: 10000 })
    const shown = rowsNow().map((r) => rtext(r))
    api.forEach((a, i) => expect(shown[i]).toContain(a.finding.number))
  })

  it('has the filter controls with All as first option', async () => {
    await openBoard('bob')
    await boardReady()
    expect(optionTexts(screen.getByLabelText('Status'))[0]).toBe('All')
    expect(optionTexts(screen.getByLabelText('Assignee'))[0]).toBe('All')
    expect(screen.getByLabelText('Search')).toBeInTheDocument()
    expect(screen.getByLabelText('Overdue only')).toHaveProperty('type', 'checkbox')
  })

  it('Status filter narrows the list to the matching actions', async () => {
    await openBoard('bob')
    await boardReady()
    const all = (await actions()).length
    await pick(screen.getByLabelText('Status'), 'Done')
    const done = await actions('?status=done')
    expect(done.length).toBeGreaterThan(0)
    expect(done.length).toBeLessThan(all)
    await waitFor(() => expect(rowsNow()).toHaveLength(done.length), { timeout: 10000 })
    rowsNow().forEach((r) => expect(word(rtext(r), 'Done')).toBe(true))
    await pick(screen.getByLabelText('Status'), 'All')
    await waitFor(() => expect(rowsNow()).toHaveLength(all), { timeout: 10000 })
  })

  it('Assignee filter narrows the list to one person', async () => {
    await openBoard('bob')
    await boardReady()
    const all = (await actions()).length
    await pickUser(screen.getByLabelText('Assignee'), 'carol')
    const mine = await actions(`?assignee_id=${uid('carol')}`)
    expect(mine.length).toBeGreaterThan(0)
    expect(mine.length).toBeLessThan(all)
    await waitFor(() => expect(rowsNow()).toHaveLength(mine.length), { timeout: 10000 })
    rowsNow().forEach((r) => expect(rtext(r).toLowerCase()).toContain('carol'))
  })

  it('Overdue only shows just the overdue actions', async () => {
    await openBoard('bob')
    await boardReady()
    const all = (await actions()).length
    const od = await actions('?overdue=true')
    expect(od.length).toBeGreaterThan(0)
    expect(od.length).toBeLessThan(all)
    await user().click(screen.getByLabelText('Overdue only'))
    await waitFor(() => expect(rowsNow()).toHaveLength(od.length), { timeout: 10000 })
    rowsNow().forEach((r) => expect(word(rtext(r), 'Overdue')).toBe(true))
    await user().click(screen.getByLabelText('Overdue only'))
    await waitFor(() => expect(rowsNow()).toHaveLength(all), { timeout: 10000 })
  })

  it('Search narrows by finding description, case-insensitively, and can empty the list', async () => {
    await openBoard('bob')
    await boardReady()
    await user().type(screen.getByLabelText('Search'), `${tag.toUpperCase()} future`)
    await waitFor(() => expect(rowsNow()).toHaveLength(1), { timeout: 10000 })
    expect(rtext(rowsNow()[0])).toContain(F.future.number)
    await user().clear(screen.getByLabelText('Search'))
    await user().type(screen.getByLabelText('Search'), 'no-such-description-xyz')
    await seeText('No corrective actions')
    expect(rowsNow()).toHaveLength(0)
  })

  it('combined filters behave like the server combination', async () => {
    await openBoard('bob')
    await boardReady()
    await pick(screen.getByLabelText('Status'), 'Open')
    await user().click(screen.getByLabelText('Overdue only'))
    const exp = await actions('?status=open&overdue=true')
    expect(exp.length).toBeGreaterThan(0)
    await waitFor(() => expect(rowsNow()).toHaveLength(exp.length), { timeout: 10000 })
    expect(rtext(rowsNow()[0])).toContain(exp[0].finding.number)
  })

  it('shows the empty state and zero counts for a project without actions', async () => {
    await openBoard('erin', Q)
    await seeText('No corrective actions')
    expect(rowsNow()).toHaveLength(0)
    await waitFor(() => expect(norm(screen.getByTestId('count-total').textContent)).toBe('0'), { timeout: 10000 })
    for (const k of ['open', 'in_progress', 'done', 'overdue']) expect(norm(screen.getByTestId('count-' + k).textContent)).toBe('0')
  })

  it('shows a loading text first', async () => {
    await openBoard('bob', P, (s) => { s.delayMs = 300 })
    await seeText('Loading…')
    await boardReady()
  })

  it('shows the failure text with Retry, and Retry loads the data', async () => {
    const s = await openBoard('bob', P, (x) => { x.failIf = /corrective-actions/ })
    await seeText('Failed to load corrective actions')
    expect(rowsNow()).toHaveLength(0)
    const retry = screen.getByRole('button', { name: 'Retry' })
    s.failIf = null
    await user().click(retry)
    await boardReady()
    expect(hasText('Failed to load corrective actions')).toBe(false)
  })
})
