import type { Departure } from '../api'
import { clock, dayLabel, dayOf } from '../format'
import { RouteSign } from './RouteSign'

export function DepartureBoard({ departures }: { departures: Departure[] }) {
  const today = dayOf(new Date())
  return (
    <ul className="board">
      {departures.map((d, index) => (
        <li key={`${d.route_id}-${d.departs_at}-${index}`}>
          <RouteSign id={d.route_id} label={d.route} type={d.route_type} />
          <span className="board__to">{d.headsign}</span>
          <span className="board__when">
            <strong className={d.wait_minutes <= 1 ? 'now' : undefined}>
              {d.wait_minutes < 1 ? 'Şimdi' : formatWait(d.wait_minutes)}
            </strong>
            <time dateTime={d.departs_at}>
              {dayLabel(d.departs_at, today)}
              {clock(d.departs_at)}
            </time>
          </span>
        </li>
      ))}
    </ul>
  )
}

function formatWait(minutes: number): string {
  if (minutes < 60) return `${minutes} dk`
  const rest = minutes % 60
  return `${Math.floor(minutes / 60)} sa${rest ? ` ${rest} dk` : ''}`
}
