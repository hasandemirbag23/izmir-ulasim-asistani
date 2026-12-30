import { useMemo, useState } from 'react'
import { useParams } from 'react-router'
import type { Departure, StationDetail } from '../api'
import { DepartureBoard } from '../components/DepartureBoard'
import { RouteSign } from '../components/RouteSign'
import { Empty, Failure, Loading } from '../components/Status'
import { useMapContent } from '../map/MapContext'
import { useApi } from '../useApi'

const WINDOWS = [
  { minutes: 30, name: '30 dakika' },
  { minutes: 60, name: '1 saat' },
  { minutes: 180, name: '3 saat' },
]
const REFRESH_MS = 30_000
const API_LIMIT = 50

export function StationPage() {
  const { id } = useParams()
  const [minutes, setMinutes] = useState(60)
  const station = useApi<StationDetail>(`/api/stations/${id}`)
  const departures = useApi<Departure[]>(
    `/api/stations/${id}/departures?minutes=${minutes}`,
    REFRESH_MS,
  )

  useMapContent(
    useMemo(
      () => (station.data ? { points: [station.data], color: '#0b3c5d', large: true } : null),
      [station.data],
    ),
  )

  if (station.error && !station.data) {
    return (
      <div className="page">
        <Failure message={station.error} onRetry={station.retry} />
      </div>
    )
  }
  return (
    <div className="page">
      <h1>{station.data?.name ?? 'Durak yükleniyor'}</h1>
      <section>
        <div className="section-head">
          <h2>Yaklaşan seferler</h2>
          <div className="choice" role="group" aria-label="Süre">
            {WINDOWS.map((window) => (
              <button
                key={window.minutes}
                type="button"
                aria-pressed={minutes === window.minutes}
                onClick={() => setMinutes(window.minutes)}
              >
                {window.name}
              </button>
            ))}
          </div>
        </div>
        {departures.loading && <Loading />}
        {departures.error && <Failure message={departures.error} onRetry={departures.retry} />}
        {departures.data?.length === 0 && (
          <Empty>
            <p>Bu süre içinde kalkan sefer yok.</p>
            {minutes < 1440 && (
              <button type="button" onClick={() => setMinutes(1440)}>
                Sonraki 24 saate bak
              </button>
            )}
          </Empty>
        )}
        {departures.data && departures.data.length > 0 && (
          <>
            <DepartureBoard departures={departures.data} />
            {departures.data.length === API_LIMIT && (
              <p className="hint">İlk {API_LIMIT} sefer gösteriliyor.</p>
            )}
          </>
        )}
      </section>
      {station.data && (
        <section>
          <h2>Buradan geçen hatlar</h2>
          <PassingRoutes station={station.data} />
        </section>
      )}
    </div>
  )
}

function PassingRoutes({ station }: { station: StationDetail }) {
  const unique = [...new Map(station.routes.map((route) => [route.id, route])).values()]
  if (unique.length === 0) return <Empty>Bu duraktan geçen hat yok.</Empty>
  return (
    <ul className="signs">
      {unique.map((route) => (
        <li key={route.id}>
          <RouteSign id={route.id} label={route.label} type={route.route_type} />
        </li>
      ))}
    </ul>
  )
}
