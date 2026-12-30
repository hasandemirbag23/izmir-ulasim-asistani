import { createContext, useContext, useEffect } from 'react'

export interface MapPoint {
  id: number // istasyon kimliği; tıklanınca durak sayfası açılır
  name: string
  lat: number
  lon: number
}

export interface MapContent {
  points: MapPoint[]
  line?: [number, number][]
  color: string
  numbered?: boolean // noktalar listedeki sıra numarasıyla etiketlenir
  large?: boolean // tek durak ya da arama sonucu: büyük nokta
}

export const MapContentContext = createContext<MapContent | null>(null)
export const MapSetterContext = createContext<(content: MapContent | null) => void>(() => {})

/** Sayfanın haritada göstermek istediği içerik. Her çizimde yeni nesne verilmemeli (useMemo). */
export function useMapContent(content: MapContent | null) {
  const show = useContext(MapSetterContext)
  useEffect(() => show(content), [show, content])
}
