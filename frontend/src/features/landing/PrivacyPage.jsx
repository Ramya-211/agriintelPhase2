import { Link } from 'react-router-dom';
import Logo from '../../components/layout/Logo.jsx';

export default function PrivacyPage() {
  return (
    <div className="auth" style={{ alignItems: 'start' }}>
      <article className="auth__card" style={{ width: 'min(720px, 100%)', gap: 12 }}>
        <Link to="/"><Logo /></Link>
        <h1 className="auth__title">Privacy</h1>
        <p className="small muted">A plain description of what this application stores. It is not legal advice: the organisation running this deployment is responsible for its own privacy policy.</p>
        <h2 style={{ fontSize: 18 }}>What is stored</h2>
        <ul className="small" style={{ paddingLeft: 20, display: 'grid', gap: 6 }}>
          <li>Your account: name, email address and a password hash (the password itself is never stored).</li>
          <li>Your farm records: farms, plots, crops, calendar activities, soil values, analyses, weather snapshots, alerts and Copilot conversations.</li>
          <li>A session cookie that keeps you signed in.</li>
        </ul>
        <h2 style={{ fontSize: 18 }}>Who can see it</h2>
        <p className="small">Only you, through your signed-in account. Every request is checked against your account on the server.</p>
        <h2 style={{ fontSize: 18 }}>Third parties</h2>
        <p className="small">Your farm&apos;s coordinates are sent to Open-Meteo to fetch weather. Your Copilot questions, with the farm records needed to answer them, are sent to the language-model provider configured by the deployment.</p>
        <p className="small"><Link to="/">Back to home</Link></p>
      </article>
    </div>
  );
}
