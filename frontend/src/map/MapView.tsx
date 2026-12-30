import 'leaflet/dist/leaflet.css'
import L from 'leaflet'
import { useContext, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { MapContentContext } from './MapContext'

const IZMIR: L.LatLngTuple = [38.42, 27.13]

export default function MapView() {
  const content = useContext(MapContentContext)
  const navigate = useNavigate()
  const element = useRef<HTMLDivElement>(null)
  const map = useRef<L.Map>(null)
  const [tilesFailed, setTilesFailed] = useState(false)

  useEffect(() => {
    const created = L.map(element.current!, { center: IZMIR, zoom: 12 })
    const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> katkıcıları',
    }).addTo(created)
    tiles.on('tileerror', () => setTilesFailed(true))
    tiles.on('tileload', () => setTilesFailed(false))
    const resize = new ResizeObserver(() => created.invalidateSize())
    resize.observe(element.current!)
    map.current = created
    return () => {
      resize.disconnect()
      created.remove()
      map.current = null
    }
  }, [])

  useEffect(() => {
    if (!map.current || !content || content.points.length === 0) return
    const { points, lines = [], color, large, numbered } = content
    map.current.invalidateSize()
    const dot = map.current.getSize().y < 300 ? 3 : 5 // telefonda noktalar çizgiyi kapatmasın
    const layer = L.layerGroup().addTo(map.current)
    for (const line of lines) {
      L.polyline(line.points, { color: '#fff', weight: 9 }).addTo(layer)
      L.polyline(line.points, {
        color: line.color,
        weight: 5,
        dashArray: line.dashed ? '1 9' : undefined,
      }).addTo(layer)
    }
    for (const [index, point] of points.entries()) {
      const label = document.createElement('span') // ad HTML olarak yorumlanmaz
      label.textContent = numbered ? String(index + 1) : (point.label ?? point.name)
      L.circleMarker([point.lat, point.lon], {
        radius: large || point.label ? dot + 4 : dot,
        color: point.color ?? color,
        weight: dot === 3 ? 2 : 3,
        fillColor: '#fff',
        fillOpacity: 1,
      })
        .bindTooltip(label, {
          direction: 'top',
          permanent: numbered || point.label !== undefined || (large && points.length === 1),
        })
        .on('click', () => navigate(`/durak/${point.id}`))
        .addTo(layer)
    }
    map.current.fitBounds(
      [
        ...points.map((p): L.LatLngTuple => [p.lat, p.lon]),
        ...lines.flatMap((line) => line.points),
      ],
      {
        // Telefonda sol üstteki düğmeler durak adlarının üstüne gelmesin.
        paddingTopLeft: dot === 3 ? [90, 48] : [36, 36],
        paddingBottomRight: [36, 36],
        maxZoom: 16,
        animate: false,
      },
    )
    return () => void layer.remove()
  }, [content, navigate])

  return (
    <aside className="map" aria-label="Harita">
      <div ref={element} className="map__canvas" />
      {tilesFailed && (
        <p className="map__note">Harita zemini yüklenemedi. İnternet bağlantısı gerekiyor.</p>
      )}
    </aside>
  )
}
