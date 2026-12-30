import { expect, test } from 'vitest'
import { applyEvent } from './ChatProvider'
import { readEvents, type StreamEvent } from './stream'
import type { Answer } from './types'

function streamOf(...chunks: Uint8Array[]): ReadableStream<Uint8Array> {
  return new ReadableStream({
    start(controller) {
      chunks.forEach((chunk) => controller.enqueue(chunk))
      controller.close()
    },
  })
}

async function collect(stream: ReadableStream<Uint8Array>) {
  const events: StreamEvent[] = []
  for await (const event of readEvents(stream)) events.push(event)
  return events
}

test('olaylar ağ paketlerinin nerede bölündüğünden etkilenmez', async () => {
  const bytes = new TextEncoder().encode(
    'event: step\ndata: {"text":"Soru anlaşılıyor"}\n\n: ping\n\nevent: token\ndata: {"text":"Üçyol"}\n\n',
  )
  const expected = [
    { event: 'step', data: { text: 'Soru anlaşılıyor' } },
    { event: 'token', data: { text: 'Üçyol' } },
  ]
  for (let cut = 1; cut < bytes.length; cut++) {
    expect(await collect(streamOf(bytes.slice(0, cut), bytes.slice(cut)))).toEqual(expected)
  }
})

test('denetimden geçmeyen cümlenin yerine doğrusu yazılır', () => {
  let answer: Answer = { text: '', step: 'Cevap yazılıyor' }
  answer = applyEvent(answer, { event: 'token', data: { text: 'Saat 99' } })
  answer = applyEvent(answer, { event: 'replace', data: { text: 'Saat 08:05' } })
  expect(answer).toEqual({ text: 'Saat 08:05', step: null })
})
