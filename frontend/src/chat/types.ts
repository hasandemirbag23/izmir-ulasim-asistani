import type {
  Departure,
  DirectRoute,
  Ride,
  RouteSummary,
  ServiceSpan,
  StationRoute,
  StationSummary,
  Transfer,
} from '../api'

interface ResultBase {
  station_id: number | null
  station: string | null
  destination: string | null
  route_id: number | null
  route: string | null
}

export type ChatResult = ResultBase &
  (
    | { kind: 'departures'; departures: Departure[]; total: number }
    | { kind: 'routes'; routes: StationRoute[] }
    | { kind: 'spans'; day: string; spans: ServiceSpan[] }
    | { kind: 'direct'; routes: DirectRoute[]; rides: Ride[] }
    | { kind: 'transfer'; paths: Transfer[]; rides: Ride[] }
    | { kind: 'itinerary'; directions: { headsign: string; stops: string[] }[] }
  )

export type ChatOption = StationSummary | RouteSummary

export interface Diagnostics {
  timings: Partial<
    Record<'select_tool_ms' | 'first_token_ms' | 'write_answer_ms' | 'db_ms' | 'total_ms', number>
  >
  queries: { name: string; ms: number; rows: number }[]
}

export interface Answer {
  text: string
  step: string | null
  tool?: { name: string; arguments: Record<string, unknown> }
  result?: ChatResult
  options?: ChatOption[]
  diagnostics?: Diagnostics
  failed?: boolean
}

export interface Turn {
  id: number
  question: string
  answer: Answer
}
