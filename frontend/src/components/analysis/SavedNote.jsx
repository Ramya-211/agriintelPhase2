import { Link } from 'react-router-dom';
import { CheckCircle2 } from 'lucide-react';
import { fmtDateTime } from '../../lib/format.js';

/** Rendered only from a server response that contains an id: the UI never claims a save the server didn't confirm. */
export default function SavedNote({ result }) {
  if (!result?.id) return null;
  return (
    <p className="small row" style={{ color: 'var(--success)' }}>
      <CheckCircle2 size={16} aria-hidden="true" />
      Saved to your history (#{result.id}, {fmtDateTime(result.created_at)}){result.is_demo ? ' · demo data' : ''}. <Link to={`/app/history/${result.id}`}>View record</Link>
    </p>
  );
}
