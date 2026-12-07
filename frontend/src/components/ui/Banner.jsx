import { AlertTriangle, CheckCircle2, Info, XCircle } from 'lucide-react';

const ICON = { info: Info, warn: AlertTriangle, error: XCircle, success: CheckCircle2 };

/** Inline notice. tone: info | warn | error | success. role=alert only for errors so screen readers announce failures. */
export default function Banner({ tone = 'info', title, children, action, className = '' }) {
  const Icon = ICON[tone];
  return (
    <div className={`ag-banner ag-banner--${tone} ${className}`} role={tone === 'error' ? 'alert' : 'status'}>
      <Icon size={18} aria-hidden="true" className="ag-banner__icon" />
      <div className="ag-banner__body">
        {title && <strong className="ag-banner__title">{title}</strong>}
        {children && <div>{children}</div>}
      </div>
      {action}
    </div>
  );
}
