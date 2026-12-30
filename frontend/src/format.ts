const TIME = new Intl.DateTimeFormat('tr-TR', {
  hour: '2-digit',
  minute: '2-digit',
  timeZone: 'Europe/Istanbul',
})
const DAY = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Istanbul' }) // YYYY-MM-DD

export const clock = (iso: string) => TIME.format(new Date(iso))

/** İstanbul saatine göre gün; tarayıcı başka saat diliminde olsa da doğrudur. */
export const dayOf = (moment: string | Date) => DAY.format(new Date(moment))

export const longDate = (day: string) =>
  new Intl.DateTimeFormat('tr-TR', { dateStyle: 'long', timeZone: 'UTC' }).format(new Date(day))

/** Son sefer gece yarısını aşıyorsa bunu belirtir. */
export const clockOn = (iso: string, day: string) =>
  dayOf(iso) > day ? `${clock(iso)} (ertesi gün)` : clock(iso)

export const KINDS: Record<number, { name: string; className: string; color: string }> = {
  0: { name: 'Tramvay', className: 'tramvay', color: '#1e7b4b' },
  1: { name: 'Metro', className: 'metro', color: '#1746c7' },
  3: { name: 'Otobüs', className: 'otobus', color: '#c62f2b' },
}

export const kindOf = (routeType: number) => KINDS[routeType] ?? KINDS[3]!

/** Bugünden sonraki seferin günü: "yarın " ya da "1 Oca ". */
export const dayLabel = (iso: string, today: string) => {
  const day = dayOf(iso)
  if (day <= today) return ''
  const days = (Date.parse(day) - Date.parse(today)) / 86_400_000
  if (days === 1) return 'yarın '
  const short = new Intl.DateTimeFormat('tr-TR', { day: 'numeric', month: 'short', timeZone: 'UTC' })
  return `${short.format(new Date(day))} `
}
