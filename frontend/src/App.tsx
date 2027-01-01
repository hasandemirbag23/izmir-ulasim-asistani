import { lazy, Suspense, useContext } from 'react'
import { Link, NavLink, Route, Routes, useLocation } from 'react-router'
import { ChatProvider } from './chat/ChatProvider'
import { SourceNote } from './components/SourceNote'
import { MapContentContext } from './map/MapContext'
import { MapProvider } from './map/MapProvider'
import { AssistantPage } from './pages/AssistantPage'
import { RoutePage } from './pages/RoutePage'
import { SearchPage } from './pages/SearchPage'
import { StationPage } from './pages/StationPage'

// Harita kütüphanesi büyük; sayfa onu beklemeden açılır.
const MapView = lazy(() => import('./map/MapView'))

export function App() {
  return (
    <ChatProvider>
      <MapProvider>
        <Layout />
      </MapProvider>
    </ChatProvider>
  )
}

function Layout() {
  const { pathname } = useLocation()
  const content = useContext(MapContentContext)
  // Telefonda harita yalnızca gösterecek bir durak, hat ya da yol varken yer kaplar.
  const hasPlace =
    /^\/(durak|hat)\//.test(pathname) ||
    (pathname === '/asistan' && content?.lines !== undefined)
  return (
    <div className={hasPlace ? 'app app--place' : 'app'}>
      <header className="top">
        <Link to="/" className="brand">
          <span>İzmir</span> ulaşım
        </Link>
        <nav aria-label="Ana menü">
          <NavLink to="/" end>
            Durak ve hat ara
          </NavLink>
          <NavLink to="/asistan">Asistana sor</NavLink>
        </nav>
      </header>
      <main className="panel">
        <Routes>
          <Route index element={<SearchPage />} />
          <Route path="durak/:id" element={<StationPage />} />
          <Route path="hat/:id" element={<RoutePage />} />
          <Route path="asistan" element={<AssistantPage />} />
          <Route
            path="*"
            element={
              <div className="page">
                <h1>Sayfa bulunamadı</h1>
                <Link to="/">Durak ve hat ara</Link>
              </div>
            }
          />
        </Routes>
        {pathname === '/' && <SourceNote />}
      </main>
      <Suspense fallback={<div className="map" />}>
        <MapView />
      </Suspense>
    </div>
  )
}
