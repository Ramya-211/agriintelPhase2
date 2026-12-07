import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '../lib/apiClient.js';

/** POST an analysis; on success refresh everything that depends on saved analyses (history, dashboard, alerts, health). */
export function useAnalysis(path) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body) => api.post(path, body),
    onSuccess: (data) => {
      if (data?.id) for (const key of [['history'], ['intelligence'], ['alerts'], ['farm-health'], ['dashboard'], ['cycle'], ['soil-history']]) qc.invalidateQueries({ queryKey: key });
    },
  });
}
