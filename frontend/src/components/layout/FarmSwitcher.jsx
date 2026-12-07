import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, getSelectedFarm, setSelectedFarm } from '../../lib/apiClient.js';

/** Chooses which of the user's farms farm-scoped pages use. Only rendered when there is more than one farm. */
export default function FarmSwitcher() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['farms'], queryFn: () => api.get('/farms'), retry: false, staleTime: 30000 });
  const items = q.data?.items ?? [];
  if (items.length < 2) return null;
  const current = String(items.find((f) => String(f.id) === getSelectedFarm())?.id ?? q.data.selected_id);
  const change = (id) => {
    setSelectedFarm(id);
    qc.removeQueries({ predicate: (x) => !['me', 'farms'].includes(x.queryKey[0]) });
    qc.invalidateQueries({ queryKey: ['farms'] });
  };
  return (
    <label className="farm-switch">
      <span className="sr-only">Selected farm</span>
      <select className="ag-input ag-select farm-switch__select" value={current} onChange={(e) => change(e.target.value)} aria-label="Selected farm">
        {items.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
      </select>
    </label>
  );
}
