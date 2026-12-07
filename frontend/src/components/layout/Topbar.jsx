import { Link, useLocation } from 'react-router-dom';
import { Menu, Bell } from 'lucide-react';
import { titleFor } from '../../app/navigation.js';
import { useAuth } from '../../app/auth.jsx';
import FarmSwitcher from './FarmSwitcher.jsx';

const today = () => new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }).format(new Date());

export default function Topbar({ onMenu, unreadAlerts = 0 }) {
  const { pathname } = useLocation();
  const { user } = useAuth() ?? {};
  const initial = (user?.name || '?').trim().charAt(0).toUpperCase();
  return (
    <header className="topbar">
      <button type="button" className="topbar__menu ag-btn ag-btn--ghost ag-btn--md" onClick={onMenu} aria-label="Open navigation">
        <Menu size={20} aria-hidden="true" />
      </button>
      <span className="topbar__title">{titleFor(pathname)}</span>
      <div className="topbar__right">
        <FarmSwitcher />
        <span className="topbar__date small muted">{today()}</span>
        <Link to="/app/alerts" className="ag-btn ag-btn--ghost ag-btn--md topbar__bell"
          aria-label={unreadAlerts ? `Alerts, ${unreadAlerts} unread` : 'Alerts'}>
          <Bell size={20} aria-hidden="true" />
          {unreadAlerts > 0 && <span className="topbar__badge num">{unreadAlerts > 9 ? '9+' : unreadAlerts}</span>}
        </Link>
        <Link to="/app/settings" className="topbar__avatar" aria-label={`Account: ${user?.name ?? ''}`}>{initial}</Link>
      </div>
    </header>
  );
}
