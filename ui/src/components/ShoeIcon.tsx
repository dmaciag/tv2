import type { ShoeDirection } from '../types/pattern'

/** The ADX shoe in outline: a sharp rise, a rounded top, a drop, then a plateau and a taper to the right.
 *  The reverse is the same drawing flipped across the vertical axis. */
export function ShoeIcon({ direction }: { direction: ShoeDirection }) {
  return (
    <svg
      className="shoe-icon"
      width="30"
      height="16"
      viewBox="0 0 30 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      style={direction === 'reverse' ? { transform: 'scaleX(-1)' } : undefined}
    >
      <path d="M1 15 C4 15 5 2 9 2 C12 2 12 7 14 9 L22 9 C25 9 27 11 29 14" />
    </svg>
  )
}
