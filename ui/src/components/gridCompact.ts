import { colorSchemeDarkBlue, themeQuartz, type ColDef, type GridReadyEvent } from 'ag-grid-community'

import type { Theme } from '../types/theme'

// Tight rows, tight header, little padding.
const compact = themeQuartz.withParams({
  spacing: 3,
  fontSize: 12,
  rowHeight: 22,
  headerHeight: 24,
  cellHorizontalPadding: 6,
  headerColumnResizeHandleHeight: '60%',
})

export const compactGridTheme = (theme: Theme) => (theme === 'dark' ? compact.withPart(colorSchemeDarkBlue) : compact)

// No filter button in the header: double-click the column title instead.
export const COMPACT_COLUMN: ColDef = { suppressHeaderFilterButton: true }

export function openFilterOnHeaderDoubleClick({ api }: GridReadyEvent) {
  const grid = document.querySelector(`[grid-id="${api.getGridId()}"]`)
  grid?.addEventListener('dblclick', (event) => {
    const target = event.target as HTMLElement
    if (target.closest('.ag-header-cell-resize')) return // that one auto-sizes the column
    const colId = target.closest('.ag-header-cell')?.getAttribute('col-id')
    if (colId) api.showColumnFilter(colId)
  })
}
