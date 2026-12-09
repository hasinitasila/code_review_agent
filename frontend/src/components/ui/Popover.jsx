import { useEffect, useRef, useState } from 'react'

export function Popover({ label, trigger, triggerClassName = 'btn-secondary btn-compact', triggerAriaLabel, align = 'start', children }) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef(null)
  const triggerRef = useRef(null)

  useEffect(() => {
    if (!open) return undefined
    const focusTimer = requestAnimationFrame(() => rootRef.current?.querySelector('.ui-popover-panel button:not(:disabled), .ui-popover-panel select:not(:disabled), .ui-popover-panel input:not(:disabled)')?.focus())
    function onPointerDown(event) {
      if (!rootRef.current?.contains(event.target)) setOpen(false)
    }
    function onKeyDown(event) {
      if (event.key === 'Escape') {
        event.preventDefault()
        setOpen(false)
        triggerRef.current?.focus()
      } else if (event.key === 'Tab') {
        const items = [...(rootRef.current?.querySelectorAll('.ui-popover-panel button:not(:disabled), .ui-popover-panel select:not(:disabled), .ui-popover-panel input:not(:disabled)') || [])]
        if (!items.length) return
        if (event.shiftKey && document.activeElement === items[0]) { event.preventDefault(); items.at(-1).focus() }
        else if (!event.shiftKey && document.activeElement === items.at(-1)) { event.preventDefault(); items[0].focus() }
      }
    }
    document.addEventListener('pointerdown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('pointerdown', onPointerDown)
      document.removeEventListener('keydown', onKeyDown)
      cancelAnimationFrame(focusTimer)
    }
  }, [open])

  return (
    <div ref={rootRef} className={`ui-popover ${open ? 'is-open' : ''}`}>
      <button ref={triggerRef} type="button" className={triggerClassName} aria-label={triggerAriaLabel} aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen((value) => !value)}>{trigger}</button>
      {open && <div className={`ui-popover-panel align-${align}`} role="dialog" aria-label={label} onClick={(event) => { if (event.target.closest('button,[role="menuitem"]')) { setOpen(false); requestAnimationFrame(() => triggerRef.current?.focus()) } }} onChange={(event) => { if (event.target.matches('select,input[type="checkbox"]')) { setOpen(false); requestAnimationFrame(() => triggerRef.current?.focus()) } }}>{children}</div>}
    </div>
  )
}
