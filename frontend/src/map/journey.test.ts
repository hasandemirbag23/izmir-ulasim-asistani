import { expect, test } from 'vitest'
import type { Ride } from '../api'
import { journeyOnMap } from './journey'

const stop = (id: number) => ({ station_id: id, name: `D${id}`, lat: 38 + id / 100, lon: 27 })
const ride = (type: number, ...ids: number[]): Ride => ({
  route: 'x',
  route_type: type,
  stops: ids.map(stop),
  line: ids.map((id) => [stop(id).lat, stop(id).lon]),
})

test('aktarmalı yolda yürüyüş kesikli çizilir, duraklar adlandırılır', () => {
  const content = journeyOnMap([ride(1, 1, 2, 3), ride(3, 4, 5)])!
  expect(content.lines!.map((line) => line.dashed ?? false)).toEqual([false, true, false])
  expect(content.points.flatMap((point) => point.label ?? [])).toEqual([
    'Biniş: D1',
    'Aktarma: D3',
    'İniş: D5',
  ])
})

test('aynı durakta aktarmada yürüyüş çizilmez', () => {
  expect(journeyOnMap([ride(3, 1, 2), ride(3, 2, 3)])!.lines).toHaveLength(2)
  expect(journeyOnMap([])).toBeNull()
})
