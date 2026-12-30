import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from './App'

vi.mock('./map/MapView', () => ({ default: () => null }))
Element.prototype.scrollIntoView = () => {}

type Reply = { status?: number; body: unknown }
let replies: Record<string, Reply | (() => Response)>
let sent: { message: string; context: unknown; choice?: number }[]

beforeEach(() => {
  sent = []
  replies = { '/api/feeds': { body: [] } }
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    if (init?.method === 'POST') sent.push(JSON.parse(String(init.body)))
    const reply = replies[url]
    if (!reply) throw new TypeError('bağlantı yok')
    return typeof reply === 'function'
      ? reply()
      : new Response(JSON.stringify(reply.body), { status: reply.status ?? 200 })
  })
})
afterEach(cleanup)

const open = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )

const sse = (...events: [string, unknown][]) => () =>
  new Response(events.map(([e, d]) => `event: ${e}\ndata: ${JSON.stringify(d)}\n\n`).join(''))

const place = { lat: 38.4, lon: 27.1, route_types: [3] }
const done = (context: unknown) => ['done', { context, timings: { total_ms: 900 }, queries: [] }] as [string, unknown]

test('eşleşme yoksa ne yapılacağı söylenir', async () => {
  replies['/api/stations?q=zzz'] = { body: [] }
  replies['/api/routes?q=zzz'] = { body: [] }
  open('/?ara=zzz')
  expect(await screen.findByText(/eşleşen durak ya da hat yok/)).toBeTruthy()
})

test('arama yapılmışken menüden ana sayfaya dönülünce kutu boşalır', async () => {
  replies['/api/stations?q=zzz'] = { body: [] }
  replies['/api/routes?q=zzz'] = { body: [] }
  open('/?ara=zzz')
  await screen.findByText(/eşleşen durak ya da hat yok/)
  await userEvent.click(screen.getByRole('link', { name: 'Durak ve hat ara' }))
  await new Promise((resolve) => setTimeout(resolve, 300)) // aramanın gecikmesinden uzun
  expect(screen.getByLabelText<HTMLInputElement>('Durak ya da hat adı').value).toBe('')
  expect(screen.queryByText(/eşleşen durak/)).toBeNull()
})

test('sunucuya ulaşılamazsa hata ve yeniden deneme görünür', async () => {
  open('/durak/1')
  expect((await screen.findByRole('alert')).textContent).toMatch(/Sunucuya ulaşılamıyor/)
  replies['/api/stations/1'] = { body: { id: 1, name: 'Üçyol', ...place, stops: [], routes: [] } }
  replies['/api/stations/1/departures?minutes=60'] = { body: [] }
  await userEvent.click(screen.getByRole('button', { name: 'Yeniden dene' }))
  expect(await screen.findByRole('heading', { name: 'Üçyol' })).toBeTruthy()
})

test('belirsiz durakta seçim, bağlamla birlikte geri gönderilir', async () => {
  const options = [
    { id: 7, name: 'Cumhuriyet', routes: ['126'], ...place },
    { id: 8, name: 'Cumhuriyet', routes: ['648'], ...place },
  ]
  replies['/api/chat'] = sse(
    ['token', { text: 'Hangisini kastettiniz?' }],
    ['options', { options }],
    done({ soru: 1 }),
  )
  open('/asistan')
  await userEvent.type(screen.getByLabelText('Sorunuz'), 'Cumhuriyet’ten ne geçer?{Enter}')
  await screen.findByText(/nasıl bulundu/)
  replies['/api/chat'] = sse(['token', { text: '648 numaralı hat geçiyor.' }], done(null))
  await userEvent.click(screen.getByRole('button', { name: /648/ }))
  expect(await screen.findByText('648 numaralı hat geçiyor.')).toBeTruthy()
  expect(sent[1]).toEqual({ message: 'Cumhuriyet', context: { soru: 1 }, choice: 8 })
})

test('yanıt yarıda kesilirse kullanıcı bunu görür ve yeniden sorabilir', async () => {
  replies['/api/chat'] = sse(['token', { text: 'Üçyol dur' }])
  open('/asistan')
  await userEvent.type(screen.getByLabelText('Sorunuz'), 'ne var{Enter}')
  expect(await screen.findByText(/Sunucuya ulaşılamıyor/)).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Yeniden sor' })).toBeTruthy()
})
