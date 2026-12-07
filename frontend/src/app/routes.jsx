import { Navigate, Route, Routes } from 'react-router-dom';
import AppShell from '../components/layout/AppShell.jsx';
import DesignSystem from '../features/devtools/DesignSystem.jsx';
import LandingPage from '../features/landing/LandingPage.jsx';
import PrivacyPage from '../features/landing/PrivacyPage.jsx';
import { LoginPage, RegisterPage } from '../features/auth/AuthPages.jsx';
import { RedirectIfAuthed, RequireAuth } from './auth.jsx';
import DashboardPage from '../features/dashboard/DashboardPage.jsx';
import FarmsPage from '../features/farms/FarmsPage.jsx';
import CropDetailPage from '../features/farms/CropDetailPage.jsx';
import CalendarPage from '../features/calendar/CalendarPage.jsx';
import ReportsPage from '../features/reports/ReportsPage.jsx';
import CropAdvisorPage from '../features/crop/CropAdvisorPage.jsx';
import YieldPage from '../features/yield/YieldPage.jsx';
import WeatherPage from '../features/weather/WeatherPage.jsx';
import AlertsPage from '../features/alerts/AlertsPage.jsx';
import HistoryPage, { HistoryDetail } from '../features/history/HistoryPage.jsx';
 
import ProfilePage from '../features/profile/ProfilePage.jsx';
import SettingsPage from '../features/settings/SettingsPage.jsx';
import CopilotPage from '../features/copilot/CopilotPage.jsx';

export default function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route path="/privacy" element={<PrivacyPage />} />
      <Route path="/login" element={<RedirectIfAuthed><LoginPage /></RedirectIfAuthed>} />
      <Route path="/register" element={<RedirectIfAuthed><RegisterPage /></RedirectIfAuthed>} />
      <Route path="/design" element={<DesignSystem />} />
      <Route path="/app" element={<RequireAuth><AppShell /></RequireAuth>}>
        <Route index element={<Navigate to="overview" replace />} />
        <Route path="overview" element={<DashboardPage />} />
        <Route path="farms" element={<FarmsPage />} />
        <Route path="crops/:id" element={<CropDetailPage />} />
        <Route path="calendar" element={<CalendarPage />} />
        <Route path="reports" element={<ReportsPage />} />
        <Route path="crop" element={<CropAdvisorPage />} />
        <Route path="yield" element={<YieldPage />} />
        <Route path="weather" element={<WeatherPage />} />
        <Route path="alerts" element={<AlertsPage />} />
       
        <Route path="history" element={<HistoryPage />} />
        <Route path="history/:id" element={<HistoryDetail />} />
        <Route path="copilot" element={<CopilotPage />} />
        <Route path="profile" element={<ProfilePage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="analytics" element={<Navigate to="/app/health" replace />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
