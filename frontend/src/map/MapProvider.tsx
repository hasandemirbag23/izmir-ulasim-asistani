import { useState, type ReactNode } from 'react'
import { MapContentContext, MapSetterContext, type MapContent } from './MapContext'

export function MapProvider({ children }: { children: ReactNode }) {
  const [content, setContent] = useState<MapContent | null>(null)
  return (
    <MapSetterContext value={setContent}>
      <MapContentContext value={content}>{children}</MapContentContext>
    </MapSetterContext>
  )
}
