import { NavLink, useLocation } from 'react-router-dom';
import { LogOut } from 'lucide-react';
import { NAV_GROUPS, isActivePath } from '../../app/navigation.js';
import Logo from './Logo.jsx';

export default function Sidebar({ open, onClose, onLogout }) {
  const { pathname } = useLocation();
  return (
    <>
      {open && <div className="scrim" onClick={onClose} aria-hidden="true" />}
      <aside className={`sidebar ${open ? 'sidebar--open' : ''}`} aria-label="Primary">
        <div className="sidebar__brand"><Logo light /></div>
        <nav className="sidebar__nav">
          {NAV_GROUPS.map((group, gi) => (
            <div className="sidebar__group" key={gi}>
              {group.label && <div className="sidebar__group-label">{group.label}</div>}
              {group.items.map((item) => {
                const { to, label, icon: Icon } = item;
                const active = isActivePath(item, pathname);
                return (
                  <NavLink key={to} to={to} onClick={onClose} title={label} aria-current={active ? 'page' : undefined}
                    className={`nav-item ${active ? 'nav-item--active' : ''}`}>
                    <Icon size={18} aria-hidden="true" />
                    <span className="nav-item__label">{label}</span>
                  </NavLink>
                );
              })}
            </div>
          ))}
        </nav>
        <button type="button" className="nav-item sidebar__logout" onClick={onLogout} title="Log out">
          <LogOut size={18} aria-hidden="true" />
          <span className="nav-item__label">Log out</span>
        </button>
      </aside>
    </>
  );
}
