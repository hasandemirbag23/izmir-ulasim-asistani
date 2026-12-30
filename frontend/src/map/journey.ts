import type { Ride } from '../api'
import { kindOf } from '../format'
import type { MapContent, MapLine, MapPoint } from './MapContext'

const WALK = '#0b3c5d'

/** Asistanın bulduğu yol: her araç kendi renginde, aradaki yürüyüş kesikli çizilir. */
export function journeyOnMap(rides: Ride[]): MapContent | null {
  const first = rides[0]?.stops[0]
  if (!first) return null
  const lines: MapLine[] = []
  const small: MapPoint[] = []
  const named: MapPoint[] = []
  rides.forEach((ride, index) => {
    const color = kindOf(ride.route_type).color
    const stops = ride.stops.map((stop) => ({ ...stop, id: stop.station_id, color }))
    const [on, off] = [stops[0]!, stops.at(-1)!]
    const before = rides[index - 1]?.stops.at(-1)
    if (before && before.station_id !== on.station_id) {
      lines.push({
        points: [
          [before.lat, before.lon],
          [on.lat, on.lon],
        ],
        color: WALK,
        dashed: true,
      })
      small.push(on)
    }
    lines.push({ points: ride.line, color })
    small.push(...stops.slice(1, -1))
    if (index === 0) named.push({ ...on, label: `Biniş: ${on.name}` })
    const role = index === rides.length - 1 ? 'İniş' : 'Aktarma'
    named.push({ ...off, label: `${role}: ${off.name}` })
  })
  // Yazılı duraklar en son çizilir, küçük noktaların altında kalmaz.
  return { points: [...small, ...named], lines, color: WALK }
}
