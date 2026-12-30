/** API'nin döndürdüğü veri tipleri ve istek fonksiyonu. */

export interface StationSummary {
  id: number
  name: string
  lat: number
  lon: number
  route_types: number[]
  routes: string[]
}

export interface RouteSummary {
  id: number
  label: string
  long_name: string
  route_type: number
  color: string | null
}

export interface StationRoute extends RouteSummary {
  direction: number
  headsign: string
}

export interface StationDetail {
  id: number
  name: string
  lat: number
  lon: number
  stops: { id: number; name: string; lat: number; lon: number }[]
  routes: StationRoute[]
}

export interface Departure {
  route_id: number
  route: string
  route_type: number
  headsign: string
  departs_at: string
  wait_minutes: number
}

export interface ServiceSpan {
  direction: number
  headsign: string
  first: string
  last: string
  trip_count: number
}

export interface RouteDirection {
  direction: number
  headsign: string
  stops: { station_id: number; name: string; lat: number; lon: number }[]
  shape: [number, number][] | null
  today: ServiceSpan | null
}

export interface RouteDetail extends RouteSummary {
  day: string
  directions: RouteDirection[]
}

export interface DirectRoute {
  route_id: number
  route: string
  route_type: number
  headsign: string
  stop_count: number
  minutes: number
  origin: string | null
  destination: string | null
}

/** Bir hatta binilen duraktan inilen durağa kadar olan bölüm. */
export interface Ride {
  route: string
  route_type: number
  stops: { station_id: number; name: string; lat: number; lon: number }[]
  line: [number, number][]
}

/** Aktarmalı yolculuğun tek araçla gidilen parçası. */
export interface Leg {
  route_id: number
  route: string
  route_type: number
  origin_id: number
  origin: string
  destination: string
  departs_at: string
  arrives_at: string
}

export interface Transfer {
  first: Leg
  second: Leg
  walk_meters: number
}

export interface FeedInfo {
  name: string
  url: string
  downloaded_on: string | null
  valid_from: string
  valid_until: string
}

export class ApiError extends Error {}

export const UNREACHABLE = 'Sunucuya ulaşılamıyor. Uygulamanın çalıştığını kontrol edip yeniden deneyin.'

export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, { signal })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new ApiError(UNREACHABLE)
  }
  if (!response.ok) {
    const body: { detail?: unknown } | null = await response.json().catch(() => null)
    if (typeof body?.detail === 'string') throw new ApiError(body.detail)
    throw new ApiError(response.status === 422 ? 'Bu adres geçerli değil.' : UNREACHABLE)
  }
  return response.json()
}
