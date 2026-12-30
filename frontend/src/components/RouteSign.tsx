import { Link } from 'react-router'
import { kindOf } from '../format'

interface Props {
  id: number
  label: string
  type: number
}

/** Hat numarası, otobüsün önündeki levha gibi. */
export function RouteSign({ id, label, type }: Props) {
  const kind = kindOf(type)
  return (
    <Link to={`/hat/${id}`} className={`sign sign--${kind.className}`} title={`${kind.name} ${label}`}>
      {label}
    </Link>
  )
}
