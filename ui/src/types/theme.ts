export type Theme = 'dark' | 'light'

const STORAGE_KEY = 'theme'

/** The theme last chosen here, or the system's until one is. */
export function initialTheme(): Theme {
  const saved = localStorage.getItem(STORAGE_KEY)
  if (saved === 'dark' || saved === 'light') return saved
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

/** The stylesheets read it from the root element. */
export function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme
}

export function saveTheme(theme: Theme) {
  localStorage.setItem(STORAGE_KEY, theme)
}
