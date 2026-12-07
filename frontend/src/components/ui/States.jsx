import { AlertTriangle, Leaf } from 'lucide-react';
import Button from './Button.jsx';

export function EmptyState({ icon: Icon = Leaf, title, body, action }) {
  return (
    <div className="ag-state" role="status">
      <div className="ag-state__icon"><Icon size={22} aria-hidden="true" /></div>
      <h3 className="ag-state__title">{title}</h3>
      {body && <p className="ag-state__body">{body}</p>}
      {action}
    </div>
  );
}

/** Accepts an ApiError (or any Error). Retry is offered whenever a handler is supplied. */
export function ErrorState({ error, onRetry, title = "We couldn't load this" }) {
  return (
    <div className="ag-state ag-state--error" role="alert">
      <div className="ag-state__icon"><AlertTriangle size={22} aria-hidden="true" /></div>
      <h3 className="ag-state__title">{title}</h3>
      <p className="ag-state__body">{error?.message ?? 'Something went wrong. Please try again.'}</p>
      {onRetry && <Button variant="secondary" onClick={onRetry}>Try again</Button>}
    </div>
  );
}
