import { Link, useNavigate } from 'react-router-dom';
import { ArrowDown, BarChart3, Bot, CalendarDays, CloudSun, Droplets, FileText, Layers, Leaf, LineChart, Sprout, TrendingUp, Tractor, CheckCircle2, ShieldCheck } from 'lucide-react';
import Logo from '../../components/layout/Logo.jsx';
import { useAuth } from '../../app/auth.jsx';
import { Check, MoveRight } from 'lucide-react';
import { useState } from 'react';
import './landing.css';

const FEATURES = [
  { icon: Sprout, title: 'Crop Recommendations', body: 'A trained model ranks crops for your soil and climate, with the factors behind the result.' },
  { icon: Layers, title: 'Soil Health Analysis', body: 'Compare your N, P and K with typical bands for your crop and see what needs attention.' },
  { icon: TrendingUp, title: 'Yield Forecasting', body: 'State-level reference estimates with ranges, clearly separate from your actual harvests.' },
  { icon: CloudSun, title: 'Weather Intelligence', body: 'Live forecasts for your farm location and alerts against documented thresholds.' },
  { icon: Bot, title: 'AI Copilot', body: 'Ask questions in plain language; answers use your own farm records and cite their sources.' },
];
const MORE = [
  { icon: CalendarDays, title: 'Crop lifecycle & calendar', body: 'Sowing to harvest: activities, reminders, overdue tasks and estimated windows labelled as estimates.' },
  { icon: Tractor, title: 'Many farms, many crops', body: 'Organise farms, plots and several crop cycles each, with a history of every season.' },
  { icon: BarChart3, title: 'Farm analytics & reports', body: 'Download PDF or CSV reports for crops, soil, forecasts, harvests and activities.' },
];
const STEPS = [
  ['Add your farm', 'Create your farms, plots and crops, with sowing dates and areas.'],
  ['Analyse', 'Check soil nutrients, get crop advice and a yield estimate.'],
  ['Plan', 'Follow your crop calendar, daily tip and weather alerts.'],
  ['Ask and review', 'Chat with the Copilot and download reports.'],
];
const BENEFITS = ['Better farm planning with one calendar for every crop', 'Decision support that shows its evidence and its limits', 'Organised records of farms, crops, soil tests and harvests', 'Daily guidance that changes by date, not on every refresh'];

function SamplePreview() {
  return (
    <div className="lp-preview" role="img" aria-label="Preview of the AgriIntel dashboard with sample values">
      <div className="lp-preview__side"><Logo light size={20} /><i /><i className="on" /><i /><i /><i /></div>
      <div className="lp-preview__main">
        <div className="lp-preview__row">
          {['Total Farms', 'Total Crops', 'Active Cycles', 'Upcoming Harvests'].map((l, i) => (<div className="lp-mini" key={l}><span>{l}</span><b>{[2, 5, 4, 2][i]}</b></div>))}
        </div>
        <div className="lp-preview__row lp-preview__row--2">
          <div className="lp-mini lp-mini--tall"><span>Current Weather</span><b>24°C</b><em>Partly cloudy</em></div>
          <div className="lp-mini lp-mini--tip"><span>Daily Farmer Tip</span><em>Mulch around crops to retain soil moisture.</em></div>
        </div>
        <div className="lp-preview__row"><div className="lp-bar"><i style={{ width: '70%' }} /></div><div className="lp-bar"><i style={{ width: '45%' }} /></div><div className="lp-bar"><i style={{ width: '25%' }} /></div></div>
      </div>
      <span className="lp-sample">Sample values for illustration</span>
    </div>
  );
}

export default function LandingPage() {
  const { user } = useAuth() ?? {};
  const nav = useNavigate();
  const scrollTo = (id) => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  return (
    <div className="lp">
      <header className="lp-nav">
        <Link to="/" className="lp-nav__brand" aria-label="AgriIntel AI home"><Logo /></Link>
        <nav className="lp-nav__links" aria-label="Sections">
          <a href="#top">Home</a><a href="#features">Features</a><a href="#how">How it works</a><a href="#benefits">Benefits</a>
        </nav>
        <div className="lp-nav__cta">
          {user ? <Link className="ag-btn ag-btn--primary ag-btn--md" to="/app/overview">Open dashboard</Link> : <>
            <Link className="lp-nav__login" to="/login">Login</Link>
            <Link className="ag-btn ag-btn--primary ag-btn--md" to="/register">Get Started</Link></>}
        </div>
      </header>

      <section id="top" className="lp-hero">
        <div className="lp-hero__copy">
          <h1>Smarter Farming<br />with AI Intelligence</h1>
          <p>AgriIntel AI helps farmers make data-driven decisions with crop recommendations, soil health analysis, yield forecasting, weather insights and an AI copilot, all in one place.</p>
          <div className="lp-hero__actions">
            <Link className="ag-btn ag-btn--primary ag-btn--lg" to={user ? '/app/overview' : '/register'}>{user ? 'Open dashboard' : 'Get Started Free'}</Link>
            {!user && <Link className="ag-btn ag-btn--secondary ag-btn--lg lp-btn-outline" to="/login">Sign In</Link>}
            <button type="button" className="ag-btn ag-btn--ghost ag-btn--lg" onClick={() => scrollTo('how')}><ArrowDown size={16} aria-hidden="true" />See how it works</button>
          </div>
        </div>
        <div className="lp-hero__art" aria-hidden="true">
        {/* <div className="lp-float lp-float--wx"><Leaf size={0} /><b>24°C</b><span>Partly cloudy</span><small>Sample</small></div> -- >
          <div className="lp-float lp-float--yield"><span>Yield Forecast</span><b>4.8 t/ha</b><small>Sample values for illustration</small></div>
          <p className="lp-hero__tag">Better Insights<br />Bigger Harvests</p> */}
        </div>
      </section>

      <section id="features" className="lp-strip" aria-label="Core features">
        {FEATURES.map(({ icon: Icon, title, body }) => (
          <article key={title} className="lp-strip__item"><span className="lp-icon"><Icon size={20} aria-hidden="true" /></span><h3>{title}</h3><p>{body}</p></article>
        ))}
      </section>

      <section className="lp-section">
        <div className="lp-section__head"><p className="lp-eyebrow">Built for the whole season</p><h2>From the first sowing to the last harvest</h2></div>
        <div className="lp-cards">{MORE.map(({ icon: Icon, title, body }) => (<article key={title} className="lp-card"><span className="lp-icon"><Icon size={20} aria-hidden="true" /></span><h3>{title}</h3><p>{body}</p></article>))}</div>
      </section>

      <section id="how" className="lp-section lp-section--mint">
        <div className="lp-section__head"><p className="lp-eyebrow">How it works</p><h2>Four steps to better decisions</h2></div>
        <ol className="lp-steps">{STEPS.map(([t, b], i) => (<li key={t}><span className="lp-steps__n">{i + 1}</span><h3>{t}</h3><p>{b}</p></li>))}</ol>
      </section>

      <section className="lp-section lp-split">
        <div><p className="lp-eyebrow">Your dashboard</p><h2>Everything about your farm, on one screen</h2>
          <p className="lp-lead">Weather, today&apos;s recommended action, crop progress, soil summary, upcoming and overdue tasks and recent activity, built from your own records. Nothing is shown unless it comes from your data or a live service.</p>
          <div className="lp-hero__actions"><Link className="ag-btn ag-btn--primary ag-btn--md" to="/register">Create your dashboard</Link></div></div>
               <SamplePreview />
      </section>

      <AboutBand />
      <HowItWorks />
      <CTA />
      <Footer />
    </div>
  );
}
function AboutBand() {
  return (
    <section className="about-band" id="about">
      <div className="about-grid">
        <div className="about-photo">
          <div className="about-photo-image" />
          <div className="photo-label">
            <Sprout size={17} />
            <span>
              <strong>Built around real farming needs</strong>
              <small>Useful information, clearly presented</small>
            </span>
          </div>
          <div className="photo-corner">FIELD NOTES — 01</div>
        </div>

        <div className="about-copy">
          <p className="section-kicker">A MORE INFORMED WAY FORWARD</p>
          <h2>
            Technology should make farming feel <em>clearer,</em> not more
            complicated.
          </h2>
          <p>
            AgriIntel AI brings agricultural data and AI-assisted guidance
            together in a way that is easier to understand and act on.
          </p>
          <ul className="about-points">
            <li><Check size={17} /> Explanations alongside recommendations</li>
            <li><Check size={17} /> Farm and crop information in one place</li>
            <li><Check size={17} /> Decision support that respects local knowledge</li>
          </ul>
          <a href="#how-it-works" className="ag-btn ag-btn--primary ag-btn--md">
            See how it works <MoveRight size={17} />
          </a>
        </div>
      </div>
    </section>
  );
}

function HowItWorks() {
  return (
    <section className="lp-section lp-section--mint" id="how-it-works">
      <div className="lp-section__head">
        <p className="lp-eyebrow">A SIMPLE PLACE TO BEGIN</p>
        <h2>Three steps. A clearer season.</h2>
        <p>Start with what you know about your farm and build from there.</p>
      </div>

      <ol className="lp-steps">
        {STEPS.slice(0, 3).map(([title, text], index) => (
          <li key={title}>
            <span className="lp-steps__n">{index + 1}</span>
            <h3>{title}</h3>
            <p>{text}</p>
          </li>
        ))}
      </ol>

      <p className="lp-note">
        AgriIntel AI provides decision-support information, not guarantees.
        Recommendations and estimates depend on data quality and availability.
      </p>
    </section>
  );
}

function CTA() {
  const { user } = useAuth() ?? {};

  return (
    <section className="lp-cta">
      <h2>Let’s grow a little more intelligently.</h2>
      <p>Bring your farm information together and start exploring insights
        that can help you plan ahead.</p>
      <div className="lp-hero__actions" style={{ justifyContent: 'center' }}>
        <Link
          className="ag-btn ag-btn--lg lp-btn-light"
          to={user ? '/app/overview' : '/register'}
        >
          {user ? 'Open dashboard' : 'Get started for free'}
        </Link>
        {!user && (
          <Link className="ag-btn ag-btn--lg lp-btn-ghost-light" to="/login">
            Already have an account? Sign in
          </Link>
        )}
      </div>
    </section>
  );
}

function Footer() {
  return (
    <footer className="lp-footer">
      <div>
        <Logo light />
        <p>Clearer agricultural insights for thoughtful decisions,
          season after season.</p>
        <p>Grow with knowledge.</p>
      </div>
      <nav aria-label="Explore">
        <h4>Explore</h4>
        <a href="#features">Features</a>
        <a href="#how-it-works">How it works</a>
        <a href="#about">About AgriIntel</a>
      </nav>
      <nav aria-label="Account">
        <h4>Get started</h4>
        <Link to="/register">Create an account</Link>
        <Link to="/login">Sign in</Link>
      </nav>
      <p className="lp-footer__fine">
        © {new Date().getFullYear()} AgriIntel AI. Forecasts and recommendations
        are advisory.
      </p>
    </footer>
  );
}


