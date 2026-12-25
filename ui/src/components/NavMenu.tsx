import './NavMenu.css'

const PAGES = [
  { id: 'charts', label: 'Superchart' },
  { id: 'shoes', label: 'Shoes' },
  { id: 'shapes', label: 'Shapes' },
  { id: 'shape-recognition', label: 'Recognize' },
  { id: 'history', label: 'History' },
] as const

export type PageId = (typeof PAGES)[number]['id']

interface Props {
  current: PageId
  onChange: (page: PageId) => void
}

export function NavMenu({ current, onChange }: Props) {
  return (
    <nav className="nav-menu" aria-label="Main">
      {PAGES.map((page) => (
        <button
          key={page.id}
          type="button"
          aria-current={page.id === current ? 'page' : undefined}
          onClick={() => onChange(page.id)}
        >
          {page.label}
        </button>
      ))}
    </nav>
  )
}
