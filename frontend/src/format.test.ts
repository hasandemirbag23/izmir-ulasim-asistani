import { expect, test } from 'vitest'
import { clock, clockOn, dayOf } from './format'

test('saatler tarayıcının değil İstanbul’un saatiyle yazılır', () => {
  expect(clock('2026-12-30T21:30:00Z')).toBe('00:30')
  expect(dayOf('2026-12-30T21:30:00Z')).toBe('2026-12-31')
})

test('gece yarısını aşan son sefer ertesi gün diye belirtilir', () => {
  expect(clockOn('2026-12-31T00:20:00+03:00', '2026-12-30')).toBe('00:20 (ertesi gün)')
  expect(clockOn('2026-12-30T23:45:00+03:00', '2026-12-30')).toBe('23:45')
})
