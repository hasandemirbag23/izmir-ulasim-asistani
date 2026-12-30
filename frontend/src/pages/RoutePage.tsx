import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router'
import type { RouteDetail } from '../api'
import { Failure, Loading } from '../components/Status'
import { clockOn, kindOf } from '../format'
import { useMapContent } from '../map/MapContext'
import { useApi } from '../useApi'

export function RoutePage() {
  const { id } = useParams()
  return <RouteView key={id} id={id} /> // başka hatta geçilince yön seçimi sıfırlanır
}

function RouteView({ id }: { id: string | undefined }) {
  const route = useApi<RouteDetail>(`/api/routes/${id}`)
  const [chosen, setChosen] = useState(0)
  const detail = route.data
  const direction = detail?.directions[chosen] ?? detail?.directions[0]
  const kind = kindOf(detail?.route_type ?? 3)

  useMapContent(
    useMemo(
      () =>
        direction
          ? {
              points: direction.stops.map((stop) => ({ ...stop, id: stop.station_id })),
              lines: [
                {
                  points:
                    direction.shape ?? direction.stops.map((s): [number, number] => [s.lat, s.lon]),
                  color: kind.color,
                },
              ],
              color: kind.color,
            }
          : null,
      [direction, kind.color],
    ),
  )

  if (route.error) {
    return (
      <div className="page">
        <Failure message={route.error} onRetry={route.retry} />
      </div>
    )
  }
  if (!detail) {
    return (
      <div className="page">
        <h1>Hat yükleniyor</h1>
        <Loading rows={6} />
      </div>
    )
  }
  return (
    <div className="page">
      <h1 className="route-title">
        <span className={`sign sign--large sign--${kind.className}`}>{detail.label}</span>
        <span>{detail.long_name}</span>
      </h1>
      {!direction ? (
        <p className="notice">Bu hattın veride seferi yok.</p>
      ) : (
        <>
          <div className="choice choice--wide" role="group" aria-label="Yön">
            {detail.directions.map((d, index) => (
              <button
                key={d.direction}
                type="button"
                aria-pressed={d === direction}
                onClick={() => setChosen(index)}
              >
                {d.headsign} yönü
              </button>
            ))}
          </div>
          {direction.today ? (
            <dl className="span">
              <div>
                <dt>Bugün ilk sefer</dt>
                <dd>{clockOn(direction.today.first, detail.day)}</dd>
              </div>
              <div>
                <dt>Son sefer</dt>
                <dd>{clockOn(direction.today.last, detail.day)}</dd>
              </div>
              <div>
                <dt>Sefer sayısı</dt>
                <dd>{direction.today.trip_count}</dd>
              </div>
            </dl>
          ) : (
            <p className="notice">Bu yönde bugün sefer yok.</p>
          )}
          <h2>{direction.stops.length} durak</h2>
          <ol className={`stops stops--${kind.className}`}>
            {direction.stops.map((stop, index) => (
              <li key={`${stop.station_id}-${index}`}>
                <Link to={`/durak/${stop.station_id}`}>{stop.name}</Link>
              </li>
            ))}
          </ol>
        </>
      )}
    </div>
  )
}
