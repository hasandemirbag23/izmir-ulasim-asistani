import { useState } from 'react'
import { Link } from 'react-router'
import type { ChatResult } from '../chat/types'
import type { Leg, Transfer } from '../api'
import { clock, clockOn } from '../format'
import { DepartureBoard } from './DepartureBoard'
import { RouteSign } from './RouteSign'

const FIRST = 5

export function ResultCard({ result }: { result: ChatResult }) {
  // Yakındaki duraklar önerildiyse her satır kendi duraklarını yazar.
  const replaced =
    result.kind === 'transfer' ||
    (result.kind === 'direct' && result.routes.some((route) => route.origin))
  return (
    <div className="card">
      {result.station_id !== null && result.station && !replaced && (
        <p className="card__place">
          <Link to={`/durak/${result.station_id}`}>{result.station}</Link>
          {result.destination && ` durağından ${result.destination} durağına`}
        </p>
      )}
      <Body result={result} />
    </div>
  )
}

function Body({ result }: { result: ChatResult }) {
  const [all, setAll] = useState(false)
  switch (result.kind) {
    case 'departures': {
      const shown = all ? result.departures : result.departures.slice(0, FIRST)
      const hidden = result.departures.length - shown.length
      return (
        <>
          <DepartureBoard departures={shown} />
          {hidden > 0 && (
            <button type="button" className="quiet" onClick={() => setAll(true)}>
              {hidden} sefer daha göster
            </button>
          )}
          {all && result.total > shown.length && (
            <p className="hint">
              {result.total} seferin ilk {shown.length} tanesi gösteriliyor.
            </p>
          )}
        </>
      )
    }
    case 'routes': {
      const unique = [...new Map(result.routes.map((route) => [route.id, route])).values()]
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
    case 'spans':
      return (
        <>
          <RouteLink result={result} />
          {result.spans.map((span) => (
            <div key={span.direction} className="card__direction">
              <p>{span.headsign} yönü</p>
              <dl className="span">
                <div>
                  <dt>İlk</dt>
                  <dd>{clockOn(span.first, result.day)}</dd>
                </div>
                <div>
                  <dt>Son</dt>
                  <dd>{clockOn(span.last, result.day)}</dd>
                </div>
              </dl>
            </div>
          ))}
        </>
      )
    case 'direct': {
      const shown = all ? result.routes : result.routes.slice(0, FIRST)
      const hidden = result.routes.length - shown.length
      return (
        <>
          <ul className="board">
            {shown.map((route) => (
              <li key={`${route.route_id}-${route.headsign}`}>
                <RouteSign id={route.route_id} label={route.route} type={route.route_type} />
                <span className="board__to">
                  {route.origin ? `${route.origin} – ${route.destination}` : route.headsign}
                </span>
                <span className="board__when">
                  <strong>{route.stop_count} durak</strong>
                  <small>{route.minutes} dk</small>
                </span>
              </li>
            ))}
          </ul>
          {hidden > 0 && (
            <button type="button" className="quiet" onClick={() => setAll(true)}>
              {hidden} hat daha göster
            </button>
          )}
        </>
      )
    }
    case 'transfer':
      return result.paths.map((path) => (
        <TransferPath key={`${path.first.route_id}-${path.second.route_id}`} path={path} />
      ))
    case 'itinerary':
      return (
        <>
          <RouteLink result={result} />
          {result.directions.map((direction) => (
            <details key={direction.headsign} className="card__direction">
              <summary>
                {direction.headsign} yönü, {direction.stops.length} durak
              </summary>
              <p>{direction.stops.join(', ')}</p>
            </details>
          ))}
        </>
      )
  }
}

function TransferPath({ path }: { path: Transfer }) {
  const { first, second, walk_meters: meters } = path
  const minutes = Math.floor(Date.parse(second.arrives_at) / 60_000) -
    Math.floor(Date.parse(first.departs_at) / 60_000)
  return (
    <div className="card__direction">
      <p>
        {clock(first.departs_at)} – {clock(second.arrives_at)}, {minutes} dk
      </p>
      <ul className="board">
        <LegRow leg={first} />
        {first.destination !== second.origin && (
          <li>
            <span className="board__to">
              {second.origin} durağına {meters} m yürüyün
            </span>
          </li>
        )}
        <LegRow leg={second} />
      </ul>
    </div>
  )
}

const LegRow = ({ leg }: { leg: Leg }) => (
  <li>
    <RouteSign id={leg.route_id} label={leg.route} type={leg.route_type} />
    <span className="board__to">
      {leg.origin} – {leg.destination}
    </span>
    <span className="board__when">
      <strong>{clock(leg.departs_at)}</strong>
    </span>
  </li>
)

function RouteLink({ result }: { result: ChatResult }) {
  if (result.route_id === null) return null
  return (
    <p className="card__place">
      <Link to={`/hat/${result.route_id}`}>{result.route} hattı</Link>
    </p>
  )
}
