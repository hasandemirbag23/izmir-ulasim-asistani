import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import type { StationDetail } from '../api'
import { useChat } from '../chat/ChatContext'
import { journeyOnMap } from '../map/journey'
import { useMapContent } from '../map/MapContext'
import { useApi } from '../useApi'
import { AnswerView } from '../components/AnswerView'

const EXAMPLES = [
  'Üçyol Metro durağından 15 dakika içinde hangi seferler geçecek?',
  'Konak İskele durağından hangi hatlar geçiyor?',
  '72 hattının bugünkü ilk ve son seferi ne zaman?',
  'Bornova Metro’dan Otogar’a aktarmasız giden hat var mı?',
]

export function AssistantPage() {
  const { turns, busy, send, reset } = useChat()
  const [text, setText] = useState('')
  const lastTurn = useRef<HTMLElement>(null)
  const last = turns.at(-1)?.answer

  useEffect(() => {
    // Cevap ekrandan uzunsa sonu değil başı, yani soru ve cümle görünür.
    lastTurn.current?.scrollIntoView({ block: 'start' })
  }, [last])

  const stationId = last?.result?.station_id
  const station = useApi<StationDetail>(stationId ? `/api/stations/${stationId}` : null)
  const options = last?.options
  const result = last?.result
  const rides = result && 'rides' in result ? result.rides : undefined
  useMapContent(
    useMemo(() => {
      const places = options?.filter((option) => 'lat' in option)
      if (places?.length) {
        return { points: places, color: '#0b3c5d', large: true, numbered: true }
      }
      const journey = rides && journeyOnMap(rides)
      if (journey) return journey
      return station.data ? { points: [station.data], color: '#0b3c5d', large: true } : null
    }, [options, rides, station.data]),
  )

  const submit = (event: FormEvent) => {
    event.preventDefault()
    const message = text.trim()
    if (!message || busy) return
    setText('')
    void send(message)
  }

  return (
    <div className="chat">
      <div className="chat__log" aria-live="polite" aria-busy={busy}>
        {turns.length === 0 && (
          <>
            <h1>Seferleri sorun</h1>
            <p className="hint">
              Cevaplar tarifeden hesaplanır. Bilet ücreti, trafik ve gecikme bilgisi yoktur.
            </p>
            <ul className="examples">
              {EXAMPLES.map((example) => (
                <li key={example}>
                  <button type="button" onClick={() => void send(example)}>
                    {example}
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
        {turns.map((turn, index) => (
          <article
            key={turn.id}
            className="turn"
            ref={index === turns.length - 1 ? lastTurn : undefined}
          >
            <p className="turn__question">{turn.question}</p>
            <AnswerView
              answer={turn.answer}
              onChoose={
                index === turns.length - 1 && !busy ? (name, id) => void send(name, id) : undefined
              }
              onRetry={
                index === turns.length - 1 && !busy ? () => void send(turn.question) : undefined
              }
            />
          </article>
        ))}
      </div>
      <form className="chat__form" onSubmit={submit}>
        <input
          aria-label="Sorunuz"
          placeholder="Sorunuzu yazın"
          value={text}
          maxLength={300}
          autoComplete="off"
          onChange={(event) => setText(event.target.value)}
        />
        <button type="submit" disabled={busy || !text.trim()}>
          Sor
        </button>
        {turns.length > 0 && (
          <button type="button" className="quiet" onClick={reset}>
            Yeni sohbet
          </button>
        )}
      </form>
    </div>
  )
}
