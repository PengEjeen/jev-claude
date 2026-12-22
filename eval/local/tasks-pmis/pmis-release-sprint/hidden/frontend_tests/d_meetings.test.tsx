// Frontend ticket D: meeting follow-ups and weekly report (5 pts). Runs against the real backend started by globalSetup.
import { beforeAll, describe, expect, it } from 'vitest'
import { fireEvent } from '@testing-library/react'
import { apiAs, baseData, cleanup, hasText, norm, openAs, screen, seeText, user, waitFor, within } from './support'

const P = baseData.projects.Apollo.id
const tag = Math.random().toString(16).slice(2, 7)
const day = (iso: string, plus: number) => {
  const d = new Date(iso + 'T00:00:00Z')
  d.setUTCDate(d.getUTCDate() + plus)
  return d.toISOString().slice(0, 10)
}
const W = '2031-03-03' // a Monday
const D = (name: string) => `${name} ${tag}`

const ids: Record<string, number> = {} // user ids by username
const meet: Record<string, number> = {} // meeting ids by key
const desc = { f1: D('order steel'), f2: D('book crane'), f3: D('check rebar'), f4: D('next week'), f5: D('prior week'), toggle: D('toggle me') }

async function mkMeeting(a: Awaited<ReturnType<typeof apiAs>>, title: string, held_on: string) {
  const r = await a.post(`/api/projects/${P}/meetings`, { title: D(title), held_on, body: '' })
  expect(r.status).toBe(201)
  return r.json.id as number
}
async function mkFu(a: Awaited<ReturnType<typeof apiAs>>, mid: number, who: string, description: string, due = '2031-04-01') {
  const r = await a.post(`/api/projects/${P}/meetings/${mid}/followups`, { assignee_id: ids[who], description, due_date: due })
  expect(r.status).toBe(201)
  return r.json
}

beforeAll(async () => {
  const a = await apiAs('alice')
  for (const m of (await a.get(`/api/projects/${P}/members`)).json as any[]) ids[m.username] = m.id
  meet.m1 = await mkMeeting(a, 'FE kickoff', W) // Monday, inside
  meet.m2 = await mkMeeting(a, 'FE review', day(W, 3))
  meet.m3 = await mkMeeting(a, 'FE sunday', day(W, 6)) // Sunday, inside, no follow-ups
  meet.m4 = await mkMeeting(a, 'FE next', day(W, 7)) // outside
  meet.m5 = await mkMeeting(a, 'FE prior', day(W, -1)) // outside
  meet.t = await mkMeeting(a, 'FE toggle', '2032-06-07')
  meet.add = await mkMeeting(a, 'FE add', '2033-05-02')
  await mkFu(a, meet.m1, 'bob', desc.f1, '2031-03-10')
  await mkFu(a, meet.m1, 'carol', desc.f2, '2031-03-11')
  const f3 = await mkFu(a, meet.m2, 'bob', desc.f3, '2031-03-12')
  expect((await a.patch(`/api/projects/${P}/followups/${f3.id}`, { done: true })).status).toBe(200)
  await mkFu(a, meet.m4, 'dave', desc.f4)
  await mkFu(a, meet.m5, 'dave', desc.f5)
  await mkFu(a, meet.t, 'bob', desc.toggle, '2032-07-01')
})

const fuRows = () => screen.queryAllByTestId('followup-row')
const rowOf = (text: string) => fuRows().find((r) => norm(r.textContent).includes(text))
const lc = (el: HTMLElement) => norm(el.textContent).toLowerCase()
const setDate = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } })
async function chooseUser(select: HTMLElement, username: string) {
  const opt = within(select).getAllByRole('option').find((o) => (o as HTMLOptionElement).value === String(ids[username]) || lc(o as HTMLElement).includes(username))
  if (!opt) throw new Error('no option for ' + username)
  await user().selectOptions(select, opt)
}
const count = (id: string) => norm(screen.queryByTestId(id)?.textContent)
const waitCounts = (meetings: string, total: string, done: string, open: string) =>
  waitFor(() => expect([count('count-meetings'), count('count-total'), count('count-done'), count('count-open')]).toEqual([meetings, total, done, open]), { timeout: 10000 })

describe('meeting detail page', () => {
  it('lists the meeting follow-ups as rows with assignee, description and due date', async () => {
    await openAs('alice', `/projects/${P}/meetings/${meet.m1}`)
    await waitFor(() => expect(fuRows()).toHaveLength(2), { timeout: 10000 })
    const r1 = rowOf(desc.f1)!, r2 = rowOf(desc.f2)!
    expect(r1 && r2).toBeTruthy()
    expect(lc(r1)).toContain('bob')
    expect(norm(r1.textContent)).toContain('2031-03-10')
    expect(lc(r2)).toContain('carol')
    expect(norm(r2.textContent)).toContain('2031-03-11')
    expect(within(r1).getByRole('checkbox', { name: `Done: ${desc.f1}` })).not.toBeChecked()
    expect(hasText(desc.f3)).toBe(false) // another meeting's follow-up is not shown
  })

  it('shows no rows for a meeting without follow-ups', async () => {
    await openAs('alice', `/projects/${P}/meetings/${meet.m3}`)
    await waitFor(() => expect(screen.getByLabelText('Description')).toBeInTheDocument(), { timeout: 10000 })
    expect(fuRows()).toHaveLength(0)
  })

  it('the done checkbox saves immediately and the state survives a reload', async () => {
    const s = await openAs('bob', `/projects/${P}/meetings/${meet.t}`)
    const box = (await screen.findByRole('checkbox', { name: `Done: ${desc.toggle}` }, { timeout: 10000 })) as HTMLInputElement
    expect(box.checked).toBe(false)
    await user().click(box)
    await waitFor(() => expect(s.calls('PATCH', /\/followups\/\d+$/).length).toBe(1), { timeout: 10000 })
    expect(s.calls('PATCH', /\/followups\/\d+$/)[0].body).toMatchObject({ done: true })
    await waitFor(() => expect((screen.getByRole('checkbox', { name: `Done: ${desc.toggle}` }) as HTMLInputElement).checked).toBe(true), { timeout: 10000 })
    const a = await apiAs('alice')
    let server = ((await a.get(`/api/projects/${P}/meetings/${meet.t}/followups`)).json as any[])[0]
    expect(server.done).toBe(true)
    expect(server.done_at).toBeTruthy()
    // a fresh render reads it back from the API
    cleanup()
    await openAs('alice', `/projects/${P}/meetings/${meet.t}`)
    const again = (await screen.findByRole('checkbox', { name: `Done: ${desc.toggle}` }, { timeout: 10000 })) as HTMLInputElement
    await waitFor(() => expect(again.checked || (screen.getByRole('checkbox', { name: `Done: ${desc.toggle}` }) as HTMLInputElement).checked).toBe(true))
    await user().click(screen.getByRole('checkbox', { name: `Done: ${desc.toggle}` }))
    await waitFor(() => expect((screen.getByRole('checkbox', { name: `Done: ${desc.toggle}` }) as HTMLInputElement).checked).toBe(false), { timeout: 10000 })
    server = ((await a.get(`/api/projects/${P}/meetings/${meet.t}/followups`)).json as any[])[0]
    expect(server.done).toBe(false)
    expect(server.done_at).toBeNull()
  })

  it('the add form offers the project members, rejects a blank description and creates a follow-up', async () => {
    const s = await openAs('bob', `/projects/${P}/meetings/${meet.add}`)
    const select = (await screen.findByLabelText('Assignee', {}, { timeout: 10000 })) as HTMLSelectElement
    await waitFor(() => expect(within(select).getAllByRole('option').length).toBeGreaterThanOrEqual(4), { timeout: 10000 })
    const opts = within(select).getAllByRole('option').map((o) => lc(o as HTMLElement) + ' ' + (o as HTMLOptionElement).value).join('|')
    for (const n of ['alice', 'bob', 'carol', 'dave']) expect(opts).toContain(n)
    expect(opts).not.toContain('erin')
    expect(fuRows()).toHaveLength(0)

    // blank description: message, nothing sent
    await user().click(screen.getByRole('button', { name: 'Add follow-up' }))
    await seeText('Description is required')
    expect(s.calls('POST', /\/followups$/)).toHaveLength(0)

    const text = D('inspect crane')
    await chooseUser(select, 'dave')
    await user().type(screen.getByLabelText('Description'), text)
    setDate('Due date', '2033-06-15')
    await user().click(screen.getByRole('button', { name: 'Add follow-up' }))
    await waitFor(() => expect(fuRows()).toHaveLength(1), { timeout: 10000 })
    const row = rowOf(text)!
    expect(lc(row)).toContain('dave')
    expect(norm(row.textContent)).toContain('2033-06-15')
    expect(s.calls('POST', /\/meetings\/\d+\/followups$/)).toHaveLength(1)
    const server = ((await (await apiAs('alice')).get(`/api/projects/${P}/meetings/${meet.add}/followups`)).json as any[])
    expect(server).toHaveLength(1)
    expect(server[0]).toMatchObject({ description: text, due_date: '2033-06-15', done: false })
    expect(server[0].assignee.id).toBe(ids.dave)
  })
})

describe('follow-ups across meetings page', () => {
  const PAGE = `/projects/${P}/meetings/followups`
  const inWeek = async () => {
    setDate('From', W)
    setDate('To', day(W, 6))
  }

  it('lists follow-ups with filters From / To (inclusive), Assignee and Status', async () => {
    const s = await openAs('alice', PAGE)
    await waitFor(() => expect(fuRows().length).toBeGreaterThanOrEqual(6), { timeout: 10000 })
    const status = screen.getByLabelText('Status') as HTMLSelectElement
    expect(within(status).getAllByRole('option').map((o) => norm(o.textContent))).toEqual(['All', 'Done', 'Open'])
    expect(within(screen.getByLabelText('Assignee')).getAllByRole('option')[0].textContent).toContain('All')
    expect(screen.getByLabelText('From')).toBeInTheDocument()
    expect(screen.getByLabelText('To')).toBeInTheDocument()

    await inWeek()
    await waitFor(() => expect(fuRows()).toHaveLength(3), { timeout: 10000 })
    expect(fuRows().map((r) => norm(r.textContent).includes(desc.f3))).toEqual([true, false, false]) // newest meeting first
    expect(hasText(desc.f4)).toBe(false)
    expect(hasText(desc.f5)).toBe(false)
    expect(s.calls('GET', /\/followups\?/).length).toBeGreaterThan(0)

    // inclusive on held_on: From = To = Monday keeps only that day's meeting
    setDate('To', W)
    await waitFor(() => expect(fuRows()).toHaveLength(2), { timeout: 10000 })
    expect(rowOf(desc.f1) && rowOf(desc.f2)).toBeTruthy()
    setDate('To', day(W, 6))
    await waitFor(() => expect(fuRows()).toHaveLength(3), { timeout: 10000 })

    await chooseUser(screen.getByLabelText('Assignee'), 'bob')
    await waitFor(() => expect(fuRows()).toHaveLength(2), { timeout: 10000 })
    expect(rowOf(desc.f1) && rowOf(desc.f3)).toBeTruthy()

    await user().selectOptions(screen.getByLabelText('Status'), 'Done')
    await waitFor(() => expect(fuRows()).toHaveLength(1), { timeout: 10000 })
    expect(rowOf(desc.f3)).toBeTruthy()

    await user().selectOptions(screen.getByLabelText('Status'), 'Open')
    await waitFor(() => expect(fuRows()).toHaveLength(1), { timeout: 10000 })
    expect(rowOf(desc.f1)).toBeTruthy()

    await user().selectOptions(screen.getByLabelText('Status'), 'All')
    await user().selectOptions(screen.getByLabelText('Assignee'), within(screen.getByLabelText('Assignee')).getAllByRole('option')[0] as HTMLOptionElement)
    await waitFor(() => expect(fuRows()).toHaveLength(3), { timeout: 10000 })
  })

  it('shows the meeting of each row and the assignee, description and due date', async () => {
    await openAs('alice', PAGE)
    await waitFor(() => expect(fuRows().length).toBeGreaterThan(0), { timeout: 10000 })
    await inWeek()
    await waitFor(() => expect(fuRows()).toHaveLength(3), { timeout: 10000 })
    const row = rowOf(desc.f2)!
    expect(lc(row)).toContain('carol')
    expect(norm(row.textContent)).toContain('2031-03-11')
    expect(norm(row.textContent)).toContain(D('FE kickoff'))
  })

  it('shows Loading… while the request runs', async () => {
    await openAs('alice', PAGE, (s) => { s.delayMs = 1500 })
    await seeText('Loading…', 5000)
    await waitFor(() => expect(fuRows().length).toBeGreaterThan(0), { timeout: 15000 })
    expect(hasText('Loading…')).toBe(false)
  })

  it('shows No follow-ups when the filters match nothing', async () => {
    await openAs('alice', PAGE)
    await waitFor(() => expect(fuRows().length).toBeGreaterThan(0), { timeout: 10000 })
    setDate('From', '2040-01-01')
    await seeText('No follow-ups')
    expect(fuRows()).toHaveLength(0)
  })

  it('shows Failed to load follow-ups with Retry, and Retry loads the list', async () => {
    const s = await openAs('alice', PAGE, (x) => { x.failIf = new RegExp(`/projects/${P}/followups`) })
    await seeText('Failed to load follow-ups')
    expect(fuRows()).toHaveLength(0)
    s.failIf = null
    await user().click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(fuRows().length).toBeGreaterThan(0), { timeout: 10000 })
    expect(hasText('Failed to load follow-ups')).toBe(false)
  })
})

describe('weekly report page', () => {
  const PAGE = `/projects/${P}/meetings/weekly`

  it('shows the four counts of the chosen week and re-queries when the week changes', async () => {
    const s = await openAs('alice', PAGE)
    const input = (await screen.findByLabelText('Week start', {}, { timeout: 10000 })) as HTMLInputElement
    expect(input).toHaveAttribute('type', 'date')
    fireEvent.change(input, { target: { value: W } })
    await waitCounts('3', '3', '1', '2') // Monday + Wednesday + Sunday meetings, 3 follow-ups, one done
    expect(s.calls('GET', /\/meetings\/weekly\?.*week_start=2031-03-03/).length).toBeGreaterThan(0)
    fireEvent.change(input, { target: { value: day(W, 7) } })
    await waitCounts('1', '1', '0', '1')
    fireEvent.change(input, { target: { value: day(W, -7) } })
    await waitCounts('1', '1', '0', '1') // M5 sits on the Sunday that ends the previous week
    fireEvent.change(input, { target: { value: '2031-01-06' } })
    await waitCounts('0', '0', '0', '0')
  })

  it('Export CSV links to the weekly export of the chosen week and the target returns that week', async () => {
    const s = await openAs('alice', PAGE)
    const input = (await screen.findByLabelText('Week start', {}, { timeout: 10000 })) as HTMLInputElement
    fireEvent.change(input, { target: { value: W } })
    await waitCounts('3', '3', '1', '2')
    await waitFor(() => expect(screen.getByRole('link', { name: 'Export CSV' }).getAttribute('href')).toContain(`week_start=${W}`), { timeout: 10000 })
    const href = screen.getByRole('link', { name: 'Export CSV' }).getAttribute('href') as string
    expect(href).toContain('/meetings/weekly/export')
    const u = new URL(href, 'http://localhost')
    const r = await s.api('GET', u.pathname + u.search)
    expect(r.status).toBe(200)
    expect(r.headers.get('content-type')).toContain('text/csv')
    const lines = r.text.trim().split(/\r?\n/)
    expect(lines[0]).toBe('meeting_date,meeting_title,assignee,description,due_date,done')
    expect(lines).toHaveLength(4)
    expect(r.text).toContain(desc.f1)
    expect(r.text).not.toContain(desc.f4)
    fireEvent.change(input, { target: { value: day(W, 7) } })
    await waitFor(() => expect(screen.getByRole('link', { name: 'Export CSV' }).getAttribute('href')).toContain(`week_start=${day(W, 7)}`), { timeout: 10000 })
  })

  it('shows Loading… and Failed to load report', async () => {
    await openAs('alice', PAGE, (s) => { s.delayMs = 1500 })
    await seeText('Loading…', 5000)
    await waitFor(() => expect(hasText('Loading…')).toBe(false), { timeout: 15000 })
  })

  it('shows Failed to load report when the request fails', async () => {
    await openAs('alice', PAGE, (s) => { s.failIf = /\/meetings\/weekly/ })
    await seeText('Failed to load report')
  })
})
