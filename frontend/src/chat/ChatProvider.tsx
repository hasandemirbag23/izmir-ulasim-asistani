import { useCallback, useMemo, useRef, useState, type ReactNode } from 'react'
import { UNREACHABLE } from '../api'
import { ChatContext } from './ChatContext'
import { readEvents, type StreamEvent } from './stream'
import type { Answer, Turn } from './types'

const WAITING: Answer = { text: '', step: 'Gönderiliyor' }

/** Akan bir olayı cevabın o ana kadarki haline işler. */
export function applyEvent(answer: Answer, { event, data }: StreamEvent): Answer {
  const body = data as Record<string, never> & { text: string }
  switch (event) {
    case 'step':
      return { ...answer, step: body.text }
    case 'tool':
      return { ...answer, tool: data as Answer['tool'] }
    case 'result':
      return { ...answer, result: data as Answer['result'] }
    case 'options':
      return { ...answer, options: body['options'] }
    case 'token':
      return { ...answer, step: null, text: answer.text + body.text }
    case 'replace': // cümle veri denetiminden geçmedi, yerine doğrusu geldi
      return { ...answer, step: null, text: body.text }
    case 'error':
      return { ...answer, step: null, text: body.text, failed: true }
    case 'done':
      return { ...answer, step: null, diagnostics: data as Answer['diagnostics'] }
    default:
      return answer
  }
}

/** Sohbet sayfa değişince kaybolmasın diye yönlendirmenin üstünde durur. */
export function ChatProvider({ children }: { children: ReactNode }) {
  const [turns, setTurns] = useState<Turn[]>([])
  const [busy, setBusy] = useState(false)
  const context = useRef<unknown>(null) // sunucunun son döndürdüğü bağlam; her soruda geri gider
  const request = useRef<AbortController>(null)
  const nextId = useRef(0)

  const send = useCallback(async (message: string, choice?: number) => {
    if (request.current) return
    const controller = new AbortController()
    request.current = controller
    const id = nextId.current++
    const update = (change: (answer: Answer) => Answer) =>
      setTurns((all) => all.map((t) => (t.id === id ? { ...t, answer: change(t.answer) } : t)))

    setBusy(true)
    setTurns((all) => [...all, { id, question: message, answer: WAITING }])
    try {
      const response = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message, context: context.current, choice }),
        signal: controller.signal,
      })
      if (!response.ok || !response.body) throw new Error(`HTTP ${response.status}`)
      let finished = false
      for await (const event of readEvents(response.body)) {
        if (event.event === 'done') {
          finished = true
          context.current = (event.data as { context: unknown }).context
        }
        update((answer) => applyEvent(answer, event))
      }
      if (!finished) throw new Error('yanıt yarıda kesildi')
    } catch {
      if (!controller.signal.aborted) {
        update((answer) => ({ ...answer, step: null, failed: true, text: UNREACHABLE }))
      }
    } finally {
      if (request.current === controller) {
        request.current = null
        setBusy(false)
      }
    }
  }, [])

  const reset = useCallback(() => {
    request.current?.abort()
    request.current = null
    context.current = null
    setTurns([])
    setBusy(false)
  }, [])

  const value = useMemo(() => ({ turns, busy, send, reset }), [turns, busy, send, reset])
  return <ChatContext value={value}>{children}</ChatContext>
}
