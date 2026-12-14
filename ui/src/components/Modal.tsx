import { useEffect, useRef, type ReactNode } from 'react'
import './Modal.css'

interface Props {
  label: string
  onClose: () => void
  children: ReactNode
}

/** A dialog over the page. Closes on ×, Escape or a click outside it. */
export function Modal({ label, onClose, children }: Props) {
  const ref = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    if (ref.current && !ref.current.open) ref.current.showModal()
  }, [])

  return (
    <dialog
      ref={ref}
      className="modal"
      aria-label={label}
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      // The body fills the dialog, so a click landing on the dialog itself is on the backdrop.
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div className="modal-body">
        <button type="button" className="modal-close" onClick={onClose} aria-label="Close">
          ×
        </button>
        {children}
      </div>
    </dialog>
  )
}
