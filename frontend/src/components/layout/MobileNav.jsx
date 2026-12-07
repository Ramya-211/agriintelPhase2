import { NavLink, useLocation } from 'react-router-dom';
import { Ellipsis } from 'lucide-react';
import { MOBILE_TABS, isActivePath } from '../../app/navigation.js';

export default function MobileNav({ onMore }) {
  const { pathname } = useLocation();
  return (
    <nav className="tabbar" aria-label="Quick navigation">
      {MOBILE_TABS.map((item) => { const { to, label, icon: Icon } = item; return (
        <NavLink key={to} to={to} className={`tabbar__item ${isActivePath(item, pathname) ? 'tabbar__item--active' : ''}`}>
          <Icon size={20} aria-hidden="true" />
          <span>{label.replace('My ', '').replace('Crop ', '').replace('AI ', '')}</span>
        </NavLink>
      ); })}
      <button type="button" className="tabbar__item" onClick={onMore}>
        <Ellipsis size={20} aria-hidden="true" /><span>More</span>
      </button>
    </nav>
  );
}
