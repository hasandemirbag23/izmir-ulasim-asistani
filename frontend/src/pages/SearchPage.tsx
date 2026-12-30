import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import type { RouteSummary, StationSummary } from '../api'
import { RouteSign } from '../components/RouteSign'
import { Empty, Failure, Loading } from '../components/Status'
import { kindOf } from '../format'
import { useMapContent } from '../map/MapContext'
import { useApi } from '../useApi'

export function SearchPage() {
  const [params, setParams] = useSearchParams()
  const [text, setText] = useState(params.get('ara') ?? '')
  const query = params.get('ara') ?? ''

  // Menüden ya da geri tuşuyla adres değiştiyse kutudaki yazı da ona uyar.
  const [shownQuery, setShownQuery] = useState(query)
  if (query !== shownQuery) {
    setShownQuery(query)
    if (query !== text.trim()) setText(query)
  }

  // Arama adres çubuğunda durur: geri tuşu ve sayfa yenileme aramayı korur.
  useEffect(() => {
    const timer = setTimeout(() => {
      if (text.trim() !== query) {
        setParams(text.trim() ? { ara: text.trim() } : {}, { replace: true })
      }
    }, 200)
    return () => clearTimeout(timer)
  }, [text, query, setParams])

  const encoded = encodeURIComponent(query)
  const stations = useApi<StationSummary[]>(query ? `/api/stations?q=${encoded}` : null)
  const routes = useApi<RouteSummary[]>(query ? `/api/routes?q=${encoded}` : null)

  useMapContent(
    useMemo(
      () =>
        stations.data && stations.data.length > 0
          ? { points: stations.data, color: '#0b3c5d', large: true }
          : null,
      [stations.data],
    ),
  )

  const error = stations.error ?? routes.error
  const nothing = stations.data?.length === 0 && routes.data?.length === 0
  return (
    <div className="page">
      <h1>Hangi durak ya da hat?</h1>
      <input
        type="search"
        className="search"
        aria-label="Durak ya da hat adı"
        placeholder="Örneğin: ucyol, Konak, 72"
        value={text}
        maxLength={100}
        autoComplete="off"
        onChange={(event) => setText(event.target.value)}
      />
      {!query && (
        <p className="hint">
          Türkçe karakter kullanmadan da arayabilirsiniz. Soru sormak isterseniz{' '}
          <Link to="/asistan">asistana yazın</Link>.
        </p>
      )}
      {error && (
        <Failure
          message={error}
          onRetry={() => {
            stations.retry()
            routes.retry()
          }}
        />
      )}
      {!error && (stations.loading || routes.loading) && <Loading />}
      {nothing && (
        <Empty>
          <p>“{query}” ile eşleşen durak ya da hat yok. Adın bir bölümünü yazmayı deneyin.</p>
        </Empty>
      )}
      {stations.data && stations.data.length > 0 && (
        <section>
          <h2>Duraklar</h2>
          <ul className="results">
            {stations.data.map((station) => (
              <li key={station.id}>
                <Link to={`/durak/${station.id}`}>
                  <strong>{station.name}</strong>
                  <StationHint station={station} />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
      {routes.data && routes.data.length > 0 && (
        <section>
          <h2>Hatlar</h2>
          <ul className="results results--routes">
            {routes.data.map((route) => (
              <li key={route.id}>
                <RouteSign id={route.id} label={route.label} type={route.route_type} />
                <Link to={`/hat/${route.id}`}>{route.long_name}</Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

/** Aynı adlı durakları ayırt etmeye yarar: türü ve geçen ilk birkaç hat. */
export function StationHint({ station }: { station: StationSummary }) {
  const kinds = station.route_types.map((type) => kindOf(type).name).join(', ')
  const shown = station.routes.slice(0, 5).join(', ')
  const more = station.routes.length > 5 ? ` ve ${station.routes.length - 5} hat daha` : ''
  return (
    <small>
      {kinds || 'Sefer yok'}
      {shown && `: ${shown}${more}`}
    </small>
  )
}
