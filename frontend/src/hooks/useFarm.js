import { useQuery } from '@tanstack/react-query';
import { api } from '../lib/apiClient.js';

export const useFarm = () => useQuery({ queryKey: ['farm'], queryFn: () => api.get('/farm') });
export const useFarmOptions = () => useQuery({ queryKey: ['farm', 'options'], queryFn: () => api.get('/farm/options'), staleTime: Infinity });
