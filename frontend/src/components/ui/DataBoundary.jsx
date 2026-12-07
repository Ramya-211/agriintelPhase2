import { Link } from 'react-router-dom';
import { MapPin, Tractor, WifiOff } from 'lucide-react';
import Skeleton from './Skeleton.jsx';
import Button from './Button.jsx';
import { EmptyState, ErrorState } from './States.jsx';

export function PageSkeleton({ rows = 3 }) {
  return (
    <div role="status" aria-label="Loading" style={{ display: 'grid', gap: 16 }}>
      {Array.from({ length: rows }, (_, i) => <Skeleton key={i} height={i === 0 ? 120 : 80} radius={12} />)}
    </div>
  );
}

/** Turns an ApiError into the right state: missing profile / missing coordinates / offline / generic. */
export function QueryError({ error, onRetry }) {
  if (error?.code === 'farm_profile_required') {
    return <EmptyState icon={Tractor} title="Create your farm profile first" body="Every analysis and alert is built from your farm profile."
      action={<Link className="ag-btn ag-btn--primary ag-btn--md" to="/app/farms?add=farm">Create farm profile</Link>} />;
  }
  if (error?.code === 'coordinates_required') {
    return <EmptyState icon={MapPin} title="Add your farm's location" body="Weather is calculated for your exact coordinates. Add latitude and longitude in your Farm Profile."
      action={<Link className="ag-btn ag-btn--primary ag-btn--md" to="/app/farms">Open My Farms</Link>} />;
  }
  if (error?.status === 0) {
    return <EmptyState icon={WifiOff} title="You appear to be offline" body={error.message}
      action={onRetry && <Button variant="secondary" onClick={onRetry}>Try again</Button>} />;
  }
  return <ErrorState error={error} onRetry={onRetry} />;
}

/** Standard loading / error / data handling for a react-query result. */
export default function DataBoundary({ query, children, skeleton = <PageSkeleton /> }) {
  if (query.isLoading) return skeleton;
  if (query.isError) return <QueryError error={query.error} onRetry={() => query.refetch()} />;
  return children(query.data);
}
