// Frontend ticket B: schedule CSV import (5 pts). Runs against the real backend started by globalSetup.
import { describe, expect, it } from 'vitest'
import { apiAs, baseData, hasText, norm, openAs, screen, seeText, settle, user, waitFor } from './support'

const P = baseData.projects.Apollo.id
const SCHEDULE = `/projects/${P}/schedule`
const HEAD = 'code,name,start_date,end_date,progress'
const tag = Math.random().toString(16).slice(2, 7).toUpperCase()
let seq = 0
const code = (n = '') => `T${tag}${++seq}${n}`
const file = (text: string) => new File([text], 'activities.csv', { type: 'text/csv' })
const csv = (...rows: string[]) => [HEAD, ...rows].join('\n') + '\n'
const D = '2024-05-01,2024-05-31'

async function api(who: string, method: 'get' | 'post', path: string, body?: any) {
  const a = await apiAs(who)
  return method === 'get' ? a.get(path) : a.post(path, body)
}
async function serverPreview(who: string, text: string) {
  const fd = new FormData()
  fd.append('file', file(text))
  return api(who, 'post', `/api/projects/${P}/activities/import/preview`, fd)
}
const activities = async () => (await api('alice', 'get', `/api/projects/${P}/activities`)).json as any[]
const importRows = () => screen.queryAllByTestId('import-row')
const btn = (name: string) => screen.getByRole('button', { name }) as HTMLButtonElement
const confirmDisabled = () => {
  const b = screen.queryByRole('button', { name: 'Confirm import' }) as HTMLButtonElement | null
  return b === null || b.disabled
}

async function openPage(who: string) {
  const s = await openAs(who, SCHEDULE)
  await waitFor(() => expect(screen.queryAllByTestId('activity-row').length).toBeGreaterThan(0), { timeout: 10000 })
  return s
}
async function openPanel() {
  await waitFor(() => expect(btn('Import CSV')).toBeEnabled(), { timeout: 10000 })
  await user().click(btn('Import CSV'))
  await waitFor(() => expect(screen.getByLabelText('CSV file')).toBeInTheDocument())
}
async function chooseAndPreview(text: string) {
  await user().upload(screen.getByLabelText('CSV file') as HTMLInputElement, file(text))
  await user().click(btn('Preview'))
}
const rowText = (el: HTMLElement) => norm(el.textContent)
// status text; cells may be glued together in textContent, so a plain substring (the test data never contains these words)
const hasWord = (text: string, word: string) => text.includes(word)

describe('schedule import panel', () => {
  it('Import CSV opens the panel with the file input and Preview; Confirm is disabled before any preview', async () => {
    await openPage('alice')
    expect(screen.queryByLabelText('CSV file')).toBeNull()
    await openPanel()
    expect(screen.getByLabelText('CSV file')).toHaveAttribute('type', 'file')
    expect(btn('Preview')).toBeInTheDocument()
    expect(confirmDisabled()).toBe(true)
    expect(importRows()).toHaveLength(0)
  })

  it('previews new and updated rows with their status text and the summary, nothing saved', async () => {
    const existing = (await activities())[0]
    const c1 = code(), c2 = code()
    const before = (await activities()).length
    const s = await openPage('alice')
    await openPanel()
    await chooseAndPreview(csv(`${c1},Pile cap A,${D},10`, `${existing.code},Renamed by preview,${D},20`, `${c2},Pile cap B,${D},30`))
    await waitFor(() => expect(importRows()).toHaveLength(3), { timeout: 10000 })
    const t = importRows().map(rowText)
    expect(hasWord(t[0], 'New') && !hasWord(t[0], 'Update') && !hasWord(t[0], 'Error')).toBe(true)
    expect(hasWord(t[1], 'Update') && !hasWord(t[1], 'New')).toBe(true)
    expect(hasWord(t[2], 'New')).toBe(true)
    expect(t[0]).toContain(c1)
    expect(t[1]).toContain(existing.code)
    await seeText('2 new, 1 updates, 0 errors')
    expect(s.calls('POST', /\/activities\/import\/preview$/)).toHaveLength(1)
    expect(s.calls('POST', /\/activities\/import$/)).toHaveLength(0)
    expect((await activities()).length).toBe(before)
    expect((await activities()).find((a) => a.code === existing.code).name).toBe(existing.name)
  })

  it('Confirm import is enabled for a clean preview, saves, reports counts and reloads the list', async () => {
    const existing = (await activities())[1]
    const c1 = code(), c2 = code()
    const n1 = `Fresh work ${c1}`, upd = `Updated ${existing.code}`
    const s = await openPage('alice')
    const rowsBefore = screen.queryAllByTestId('activity-row').length
    await openPanel()
    await chooseAndPreview(csv(`${c1},${n1},${D},40`, `${existing.code},${upd},${D},55`, `${c2},Second ${c2},${D},0`))
    await waitFor(() => expect(importRows()).toHaveLength(3), { timeout: 10000 })
    await waitFor(() => expect(confirmDisabled()).toBe(false), { timeout: 10000 })
    await user().click(btn('Confirm import'))
    await seeText('Imported 2 created, 1 updated')
    await waitFor(() => expect(screen.queryAllByTestId('activity-row')).toHaveLength(rowsBefore + 2), { timeout: 10000 })
    await waitFor(() => expect(hasText(n1)).toBe(true))
    expect(hasText(upd)).toBe(true)
    expect(importRows()).toHaveLength(0) // preview closed
    expect(s.calls('POST', /\/activities\/import$/)).toHaveLength(1)
    expect(s.calls('GET', /\/activities$/).length).toBeGreaterThanOrEqual(2) // list loaded again from the API
    const server = await activities()
    const mine = server.find((a) => a.code === c1)
    expect(mine).toMatchObject({ name: n1, start_date: '2024-05-01', end_date: '2024-05-31', progress: 40 })
    expect(server.find((a) => a.code === existing.code)).toMatchObject({ id: existing.id, name: upd, progress: 55 })
  })

  it('shows Error rows with the server messages and keeps Confirm disabled; saving nothing', async () => {
    const good = code(), bad = code(), dup = code()
    const text = csv(`${good},Fine row,${D},5`, `${bad},Broken row,2024-06-10,2024-06-01,500`, `${dup},One,${D},1`, `${dup},Two,${D},2`)
    const expected = (await serverPreview('alice', text)).json
    expect(expected.summary).toEqual({ create: 2, update: 0, error: 2 })
    const before = (await activities()).length
    await openPage('alice')
    await openPanel()
    await chooseAndPreview(text)
    await waitFor(() => expect(importRows()).toHaveLength(4), { timeout: 10000 })
    const t = importRows().map(rowText)
    expect(hasWord(t[0], 'New') && !hasWord(t[0], 'Error')).toBe(true)
    for (const i of [1, 3]) {
      expect(hasWord(t[i], 'Error')).toBe(true)
      for (const m of expected.rows[i].errors as string[]) expect(t[i]).toContain(norm(m))
    }
    expect(expected.rows[1].errors.length).toBe(2)
    await seeText('2 new, 0 updates, 2 errors')
    expect(confirmDisabled()).toBe(true)
    expect((await activities()).length).toBe(before)
  })

  it('a new file replaces the previous preview and a clean one re-enables Confirm', async () => {
    const bad = code(), ok = code()
    await openPage('alice')
    await openPanel()
    await chooseAndPreview(csv(`${bad},Broken,${D},101`))
    await seeText('0 new, 0 updates, 1 errors')
    expect(confirmDisabled()).toBe(true)
    await chooseAndPreview(csv(`${ok},Repaired,${D},100`))
    await seeText('1 new, 0 updates, 0 errors')
    await waitFor(() => expect(importRows()).toHaveLength(1))
    await waitFor(() => expect(confirmDisabled()).toBe(false))
  })

  it('shows the server detail in an alert when the file header is wrong', async () => {
    const text = 'code,title,start_date,end_date,progress\nX1,Y,2024-01-01,2024-01-02,1\n'
    const expected = (await serverPreview('alice', text)).json.detail
    expect(expected).toBeTruthy()
    await openPage('alice')
    await openPanel()
    await chooseAndPreview(text)
    const alert = await screen.findByRole('alert', {}, { timeout: 10000 })
    expect(norm(alert.textContent)).toContain(norm(expected))
    expect(importRows()).toHaveLength(0)
    expect(confirmDisabled()).toBe(true)
  })

  it('a project member (not manager) cannot import: the server detail is shown, nothing saved', async () => {
    const c = code()
    const text = csv(`${c},Member try,${D},1`)
    const res = await serverPreview('bob', text)
    expect(res.status).toBe(403)
    const before = (await activities()).length
    const s = await openPage('bob')
    await settle(s)
    // either design is fine: no usable Import CSV control for a member, or a working one that shows the server's refusal
    const open = screen.queryByRole('button', { name: 'Import CSV' }) as HTMLButtonElement | null
    if (open && !open.disabled) {
      await openPanel()
      await chooseAndPreview(text)
      const alert = await screen.findByRole('alert', {}, { timeout: 10000 })
      expect(norm(alert.textContent)).toContain(norm(res.json.detail))
      expect(importRows()).toHaveLength(0)
      expect(confirmDisabled()).toBe(true)
    }
    expect(s.calls('POST', /\/activities\/import$/)).toHaveLength(0)
    expect((await activities()).length).toBe(before)
  })
})
