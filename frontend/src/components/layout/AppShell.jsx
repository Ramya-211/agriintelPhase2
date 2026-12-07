import { useEffect, useState } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import Sidebar from './Sidebar.jsx';
import Topbar from './Topbar.jsx';
import MobileNav from './MobileNav.jsx';
import { useAuth } from '../../app/auth.jsx';
import { api } from '../../lib/apiClient.js';

export default function AppShell() {
  const [drawer, setDrawer] = useState(false);
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const auth = useAuth();
  useEffect(() => setDrawer(false), [pathname]);

  // Unread count for the bell. Real server data only; quietly absent (0) when there is no farm profile yet.
  const counts = useQuery({ queryKey: ['alerts', 'counts'], queryFn: () => api.get('/alerts?limit=1'), retry: false, staleTime: 30000, enabled: !!auth?.user });
  const unread = counts.data?.counts?.unread ?? 0;

  const logout = async () => { navigate('/', { replace: true }); await auth.logout(); };

  return (
    <div className="shell">
      <a href="#main" className="skip-link">Skip to content</a>
      <Sidebar open={drawer} onClose={() => setDrawer(false)} onLogout={logout} />
      <div className="shell__main">
        <Topbar onMenu={() => setDrawer(true)} unreadAlerts={unread} />
        <main id="main" className="shell__content"><Outlet /></main>
      </div>
      <MobileNav onMore={() => setDrawer(true)} />
    </div>
  );
}
