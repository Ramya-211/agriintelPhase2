import { useEffect, useRef } from 'react';
import { X } from 'lucide-react';

/** Accessible modal: role=dialog, labelled, Escape / backdrop closes, focus moves in and returns on close. */
export default function Modal({ title, onClose, children, wide = false, footer }) {
  const ref = useRef(null);
  useEffect(() => {
    const prev = document.activeElement;
    const el = ref.current;
    el?.querySelector('input, select, textarea, button:not([data-close])')?.focus();
    const onKey = (e) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', onKey);
    const overflow = document.body.style.overflow; document.body.style.overflow = 'hidden';
    return () => { document.removeEventListener('keydown', onKey); document.body.style.overflow = overflow; prev?.focus?.(); };
  }, [onClose]);
  return (
    <div className="modal-scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className={`modal ${wide ? 'modal--wide' : ''}`} role="dialog" aria-modal="true" aria-label={title} ref={ref}>
        <div className="modal__head"><h2>{title}</h2><button type="button" data-close className="ag-btn ag-btn--ghost ag-btn--sm" onClick={onClose} aria-label="Close"><X size={18} aria-hidden="true" /></button></div>
        <div className="modal__body">{children}</div>
        {footer && <div className="modal__foot">{footer}</div>}
      </div>
    </div>
  );
}

export function ConfirmDialog({ title, body, confirmLabel = 'Delete', busy, onConfirm, onClose, error }) {
  return (
    <Modal title={title} onClose={onClose} footer={<><button type="button" className="ag-btn ag-btn--secondary ag-btn--md" onClick={onClose}>Cancel</button>
      <button type="button" className="ag-btn ag-btn--danger ag-btn--md" disabled={busy} onClick={onConfirm}>{busy ? 'Working…' : confirmLabel}</button></>}>
      <p className="small">{body}</p>
      {error && <p className="ag-field__error mt" role="alert">{error}</p>}
    </Modal>
  );
}
