import { LayoutDashboard, Sprout, TrendingUp, CloudSun, HeartPulse, History, Sparkles, Tractor, Settings, CalendarDays, Layers, FileText } from 'lucide-react';

/** Single source of truth for navigation (sidebar, tab bar, page titles). No Market and no Satellite/IoT module exists. */
export const NAV_GROUPS = [
  {
    items: [
      { to: '/app/overview', label: 'Dashboard', icon: LayoutDashboard },
      { to: '/app/farms', label: 'My Farms', icon: Tractor, match: ['/app/farms', '/app/crops', '/app/profile'] },
      { to: '/app/calendar', label: 'Crop Calendar', icon: CalendarDays },
      { to: '/app/yield', label: 'Yield Forecast', icon: TrendingUp },
      { to: '/app/crop', label: 'Crop Advisor', icon: Sprout },
      { to: '/app/weather', label: 'Weather & Alerts', icon: CloudSun, match: ['/app/weather', '/app/alerts'] },
      { to: '/app/copilot', label: 'AI Copilot', icon: Sparkles },
      { to: '/app/reports', label: 'Reports', icon: FileText },
    ],
  },
  {
    label: 'More',
    items: [
      { to: '/app/history', label: 'History', icon: History },
      { to: '/app/settings', label: 'Settings', icon: Settings },
    ],
  },
];

export const ALL_NAV_ITEMS = NAV_GROUPS.flatMap((g) => g.items);
export const isActivePath = (item, pathname) => (item.match ?? [item.to]).some((m) => pathname === m || pathname.startsWith(`${m}/`));

/** Bottom tab bar on mobile: the most-used destinations + "More". */
export const MOBILE_TABS = ['/app/overview', '/app/farms', '/app/calendar', '/app/copilot'].map((to) => ALL_NAV_ITEMS.find((i) => i.to === to));

export const titleFor = (pathname) => ALL_NAV_ITEMS.find((i) => isActivePath(i, pathname))?.label ?? 'AgriIntel';
