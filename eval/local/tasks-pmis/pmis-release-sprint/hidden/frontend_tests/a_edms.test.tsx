// Ticket A frontend (5 pts): bulk document download on /projects/:pid/documents, against the REAL backend.
//
// How the download is observed (the page may implement it any reasonable way, but the ZIP must come from the
// bulk-download response, "no extra request"):
//  - requests: Session.log (support fetch wrapper) records every fetch with its parsed JSON body;
//  - the file hand-off: URL.createObjectURL / URL.revokeObjectURL are stubbed (jsdom has neither) and
//    HTMLAnchorElement.prototype.click is spied; the Blob given to createObjectURL is read and must be the real ZIP
//    (starts with "PK", contains the original file names of the selected documents).
//  - server errors are produced by wrapping Session.fetch so the first bulk-download answers a 409 with a detail
//    (the real error paths are covered by the backend tests).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { apiAs, hasText, norm, openAs, screen, seeText, user, waitFor, waitRows, within, type Session } from './support'

const PID = 1 // Apollo: alice manager, bob member; seed_pmis gives it 4 documents
const PATH = `/projects/${PID}/documents`
const BULK = new RegExp(`/api/projects/${PID}/documents/bulk-download$`)

type Doc = { id: number; number: string; original_name: string }
let docs: Doc[] = []
let blobs: any[] = []
let clicks: HTMLAnchorElement[] = []

async function readBlob(b: any): Promise<Uint8Array> {
  if (typeof b.arrayBuffer === 'function') return new Uint8Array(await b.arrayBuffer())
  return new Promise((res, rej) => {
    const r = new FileReader()
    r.onload = () => res(new Uint8Array(r.result as ArrayBuffer))
    r.onerror = () => rej(r.error)
    r.readAsArrayBuffer(b)
  })
}

beforeEach(async () => {
  blobs = []
  clicks = []
  ;(URL as any).createObjectURL = vi.fn((b: any) => { blobs.push(b); return 'blob:pmis-test/' + blobs.length })
  ;(URL as any).revokeObjectURL = vi.fn()
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) { clicks.push(this) })
  if (!docs.length) {
    const r = await (await apiAs('alice')).get(`/api/projects/${PID}/documents`)
    docs = (r.json as Doc[]).slice().sort((a, b) => a.id - b.id)
  }
})
afterEach(() => { vi.restoreAllMocks() })

const box = (name: string) => screen.getByRole('checkbox', { name }) as HTMLInputElement
const dl = (n: number) => screen.queryByRole('button', { name: `Download selected (${n})` }) as HTMLButtonElement | null
const bulkCalls = (s: Session) => s.calls('POST', BULK)

async function open(username = 'alice', tweak?: (s: Session) => void) {
  const s = await openAs(username, PATH, tweak)
  await waitRows(docs.length)
  return s
}

/** first POST to bulk-download answers 409 + detail, later ones go to the real server */
function failOnce(detail: string) {
  return (s: Session) => {
    const real = s.fetch
    let done = false
    s.fetch = async (input: any, init: any = {}) => {
      const url = typeof input === 'string' ? input : input?.url ?? String(input)
      if (!done && BULK.test(new URL(url, 'http://localhost').pathname)) {
        done = true
        let body: any
        try { body = JSON.parse(init.body) } catch { body = init.body }
        s.log.push({ method: 'POST', path: new URL(url, 'http://localhost').pathname, body })
        return new Response(JSON.stringify({ detail }), { status: 409, headers: { 'Content-Type': 'application/json' } })
      }
      return real(input, init)
    }
  }
}

describe('bulk download UI', () => {
  it('has the seeded documents and base data this file depends on', () => {
    expect(docs).toHaveLength(4)
    expect(docs.map((d) => d.number)).toEqual(['DOC-0001', 'DOC-0002', 'DOC-0003', 'DOC-0004'])
  })

  it('shows a labelled checkbox per row, a Select all checkbox, 0 selected and a disabled download button', async () => {
    await open()
    for (const d of docs) {
      const row = screen.getAllByTestId('document-row').find((r) => norm(r.textContent).includes(d.number))!
      expect(within(row).getByRole('checkbox', { name: `Select ${d.number}` })).not.toBeChecked()
    }
    expect(box('Select all')).not.toBeChecked()
    await seeText('0 selected')
    const b = dl(0)
    expect(b, 'button "Download selected (0)"').not.toBeNull()
    expect(b).toBeDisabled()
  })

  it('selecting rows updates N selected and the button label, deselecting goes back', async () => {
    await open()
    const u = user()
    await u.click(box('Select DOC-0002'))
    await seeText('1 selected')
    expect(box('Select DOC-0002')).toBeChecked()
    expect(box('Select DOC-0001')).not.toBeChecked()
    expect(dl(1)).toBeEnabled()
    await u.click(box('Select DOC-0004'))
    await seeText('2 selected')
    expect(dl(2)).toBeEnabled()
    await u.click(box('Select DOC-0002'))
    await seeText('1 selected')
    await u.click(box('Select DOC-0004'))
    await seeText('0 selected')
    expect(dl(0)).toBeDisabled()
  })

  it('Select all selects every row and a second click clears them', async () => {
    await open()
    const u = user()
    await u.click(box('Select all'))
    await seeText('4 selected')
    for (const d of docs) expect(box(`Select ${d.number}`)).toBeChecked()
    expect(dl(4)).toBeEnabled()
    await u.click(box('Select all'))
    await seeText('0 selected')
    for (const d of docs) expect(box(`Select ${d.number}`)).not.toBeChecked()
    expect(dl(0)).toBeDisabled()
  })

  it('Select all after a partial selection selects everything', async () => {
    await open()
    const u = user()
    await u.click(box('Select DOC-0001'))
    await seeText('1 selected')
    await u.click(box('Select all'))
    await seeText('4 selected')
    for (const d of docs) expect(box(`Select ${d.number}`)).toBeChecked()
  })

  it('downloads the selected documents: request body has the ids, Preparing… while pending, ZIP from the response, success status', async () => {
    const s = await open('alice', (x) => { x.delayMs = 700 })
    const u = user()
    await u.click(box('Select DOC-0001'))
    await u.click(box('Select DOC-0003'))
    await seeText('2 selected')
    s.log.length = 0
    await u.click(dl(2)!)

    const busy = await screen.findByRole('button', { name: 'Preparing…' })
    expect(busy).toBeDisabled()
    expect(screen.queryByRole('button', { name: /^Download selected/ })).toBeNull()

    await seeText('Downloaded 2 documents')
    const status = screen.getAllByRole('status').find((e) => norm(e.textContent).includes('Downloaded 2 documents'))
    expect(status, 'role="status" element with the success text').toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Preparing…' })).toBeNull()

    const calls = bulkCalls(s)
    expect(calls).toHaveLength(1)
    expect(calls[0].body.document_ids.slice().sort((a: number, b: number) => a - b)).toEqual([docs[0].id, docs[2].id])
    expect(calls[0].body.all).toBeUndefined()
    // the ZIP comes from that response: no extra GET of a download URL
    expect(s.calls('GET', /\/download/)).toHaveLength(0)
    expect(blobs).toHaveLength(1)
    const bytes = await readBlob(blobs[0])
    expect(String.fromCharCode(...bytes.slice(0, 2))).toBe('PK')
    const text = new TextDecoder('latin1').decode(bytes)
    expect(text).toContain(docs[0].original_name)
    expect(text).toContain(docs[2].original_name)
    expect(text).not.toContain(docs[1].original_name)
    expect(clicks.length).toBeGreaterThanOrEqual(1)
  })

  it('downloading everything with Select all sends all four documents', async () => {
    const s = await open()
    const u = user()
    await u.click(box('Select all'))
    await u.click(dl(4)!)
    await seeText('Downloaded 4 documents')
    const calls = bulkCalls(s)
    expect(calls).toHaveLength(1)
    const b = calls[0].body
    if (b.all !== undefined) expect(b).toEqual({ all: true })
    else expect(b.document_ids.slice().sort((x: number, y: number) => x - y)).toEqual(docs.map((d) => d.id))
    const bytes = await readBlob(blobs[0])
    const text = new TextDecoder('latin1').decode(bytes)
    for (const d of docs) expect(text).toContain(d.original_name)
  })

  it('a plain member can download too', async () => {
    const s = await open('bob')
    await user().click(box('Select DOC-0004'))
    await user().click(dl(1)!)
    await waitFor(() => expect(blobs).toHaveLength(1))
    expect(bulkCalls(s)[0].body.document_ids).toEqual([docs[3].id])
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
  })

  it('on a server error shows its detail in role=alert and keeps the selection, then a retry works', async () => {
    const s = await open('alice', failOnce('File of DOC-0003 is missing'))
    const u = user()
    await u.click(box('Select DOC-0001'))
    await u.click(box('Select DOC-0003'))
    await u.click(dl(2)!)
    const alert = await screen.findByRole('alert')
    expect(norm(alert.textContent)).toContain('File of DOC-0003 is missing')
    expect(screen.queryByRole('button', { name: 'Preparing…' })).toBeNull()
    await seeText('2 selected')
    expect(box('Select DOC-0001')).toBeChecked()
    expect(box('Select DOC-0003')).toBeChecked()
    expect(box('Select DOC-0002')).not.toBeChecked()
    expect(dl(2)).toBeEnabled()
    expect(hasText('Downloaded 2 documents')).toBe(false)
    expect(blobs).toHaveLength(0)
    // retry hits the real server and succeeds
    await u.click(dl(2)!)
    await seeText('Downloaded 2 documents')
    expect(bulkCalls(s)).toHaveLength(2)
    expect(blobs).toHaveLength(1)
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
  })

  it('a network failure shows an alert and keeps the selection', async () => {
    await open('alice', (x) => { x.failIf = BULK })
    const u = user()
    await u.click(box('Select all'))
    await u.click(dl(4)!)
    const alert = await screen.findByRole('alert')
    expect(norm(alert.textContent).length).toBeGreaterThan(0)
    await seeText('4 selected')
    expect(dl(4)).toBeEnabled()
    expect(blobs).toHaveLength(0)
  })

  it('keeps the single-file download link on the document page', async () => {
    await openAs('alice', `${PATH}/${docs[0].id}`)
    await waitFor(() => {
      const links = screen.getAllByRole('link').filter((a) => new RegExp(`/documents/${docs[0].id}/download$`).test(a.getAttribute('href') || ''))
      expect(links.length).toBeGreaterThanOrEqual(1)
    })
  })
})
