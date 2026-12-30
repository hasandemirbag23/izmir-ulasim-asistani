import type { FeedInfo } from '../api'
import { dayOf, longDate } from '../format'
import { useApi } from '../useApi'

/** Veri kaynağı ve geçerlilik tarihi; süresi dolan veri açıkça söylenir. */
export function SourceNote() {
  const { data } = useApi<FeedInfo[]>('/api/feeds')
  if (!data || data.length === 0) return null
  const today = dayOf(new Date())
  const expired = data.filter((feed) => feed.valid_until < today)
  const downloaded = data[0]?.downloaded_on
  return (
    <footer className="source">
      {expired.map((feed) => (
        <p key={feed.name} className="source__expired">
          {feed.name} tarifesinin süresi {longDate(feed.valid_until)} tarihinde doldu, veri
          güncellenmeli.
        </p>
      ))}
      <p>
        Tarife verisi: {data.map((feed) => feed.name).join(', ')}
        {downloaded && ` (${longDate(downloaded)})`}. Lisans: CC BY 4.0. Saatler tarifeye göredir,
        araçların anlık konumunu göstermez.
      </p>
    </footer>
  )
}
