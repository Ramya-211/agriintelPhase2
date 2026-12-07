import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Navigate, useLocation } from 'react-router-dom';
import { api, onUnauthorized } from '../lib/apiClient.js';
import Skeleton from '../components/ui/Skeleton.jsx';

const AuthContext = createContext(null);
export const useAuth = () => useContext(AuthContext);

/** Session state lives in the httpOnly cookie; the only thing kept here is who the server says we are. */
export function AuthProvider({ children }) {
  const qc = useQueryClient();
  const [expired, setExpired] = useState(false);
  const me = useQuery({
    queryKey: ['me'],
    queryFn: async () => {
      try { return await api.get('/auth/me'); } catch (e) { if (e.status === 401) return null; throw e; }
    },
    staleTime: Infinity,
  });

  // Drop every cached query except the session itself (clearing 'me' would detach the observer that drives route guards).
  const reset = useCallback((user) => {
    qc.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' });
    qc.setQueryData(['me'], user);
  }, [qc]);

  useEffect(() => onUnauthorized(() => { setExpired(true); reset(null); }), [reset]);

  const login = useCallback(async (body) => { const u = await api.post('/auth/login', body); setExpired(false); reset(u); return u; }, [reset]);
  const register = useCallback(async (body) => { const u = await api.post('/auth/register', body); setExpired(false); reset(u); return u; }, [reset]);
  const logout = useCallback(async () => { try { await api.post('/auth/logout'); } finally { setExpired(false); reset(null); } }, [reset]);
  const refresh = useCallback(() => qc.invalidateQueries({ queryKey: ['me'] }), [qc]);

  const value = useMemo(() => ({ user: me.data ?? null, loading: me.isLoading, error: me.error, expired, login, register, logout, refresh }),
    [me.data, me.isLoading, me.error, expired, login, register, logout, refresh]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function RequireAuth({ children }) {
  const { user, loading, error } = useAuth();
  const loc = useLocation();
  if (loading) return <div style={{ padding: 48, maxWidth: 480, margin: '0 auto' }} role="status" aria-label="Checking your session"><Skeleton height={24} /><Skeleton height={120} style={{ marginTop: 16 }} /></div>;
  if (error && !user) return <Navigate to="/login" state={{ from: loc.pathname, offline: true }} replace />;
  if (!user) return <Navigate to="/login" state={{ from: loc.pathname }} replace />;
  return children;
}

/** Login/register pages: signed-in visitors go straight to the app. */
export function RedirectIfAuthed({ children }) {
  const { user, loading } = useAuth();
  const loc = useLocation();
  if (loading) return null;
  if (!user) return children;
  const from = loc.state?.from;
  return <Navigate to={typeof from === 'string' && from.startsWith('/app') ? from : user.has_farm_profile ? '/app/overview' : '/app/farms?add=farm'} replace />;
}
