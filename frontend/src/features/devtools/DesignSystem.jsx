import { Sprout, Plus } from 'lucide-react';
import Button from '../../components/ui/Button.jsx';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import Badge, { SeverityBadge, DemoBadge } from '../../components/ui/Badge.jsx';
import Skeleton from '../../components/ui/Skeleton.jsx';
import { EmptyState, ErrorState } from '../../components/ui/States.jsx';
import Field from '../../components/ui/Field.jsx';
import ProgressRing from '../../components/ui/ProgressRing.jsx';
import Tooltip from '../../components/ui/Tooltip.jsx';
import Logo from '../../components/layout/Logo.jsx';

const SWATCHES = [
  ['--bg', 'Paper'], ['--surface-2', 'Surface 2'], ['--ink', 'Ink'], ['--primary', 'Field green'], ['--wheat', 'Wheat'],
  ['--sky', 'Sky'], ['--critical', 'Critical'], ['--high', 'High'], ['--medium', 'Medium'], ['--info', 'Info'],
];

function Section({ title, children }) {
  return <section style={{ marginBottom: 'var(--sp-7)' }}><h2 className="eyebrow" style={{ marginBottom: 'var(--sp-4)' }}>{title}</h2>{children}</section>;
}

/** Dev-only reference page at /design. Every UI primitive in every state. */
export default function DesignSystem() {
  return (
    <div style={{ maxWidth: 1000, margin: '0 auto', padding: 'var(--sp-7) var(--sp-5)' }}>
      <Logo size={36} />
      <h1 className="display" style={{ fontSize: 'var(--fs-2xl)', margin: 'var(--sp-5) 0 var(--sp-7)' }}>Design system</h1>

      <Section title="Colour">
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(120px, 1fr))', gap: 12 }}>
          {SWATCHES.map(([v, n]) => (
            <div key={v}><div style={{ height: 56, borderRadius: 8, background: `var(${v})`, border: '1px solid var(--border)' }} />
              <div style={{ fontSize: 12, marginTop: 6 }}>{n}</div></div>
          ))}
        </div>
      </Section>

      <Section title="Typography">
        <p className="display" style={{ fontSize: 'var(--fs-3xl)', lineHeight: 1.1 }}>4.82 <span style={{ fontSize: 'var(--fs-lg)' }} className="muted">t/ha</span></p>
        <h2 style={{ fontSize: 'var(--fs-xl)', marginTop: 16 }}>What Your Farm Intelligence Found</h2>
        <p className="muted" style={{ marginTop: 8, maxWidth: '60ch' }}>Body copy sits in Inter at 16px with generous line height so insights stay readable at a glance.</p>
      </Section>

      <Section title="Buttons">
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center' }}>
          <Button icon={Sprout}>Analyze crop</Button><Button variant="secondary">Secondary</Button>
          <Button variant="ghost">Ghost</Button><Button variant="danger">Delete</Button>
          <Button loading>Saving</Button><Button disabled>Disabled</Button>
          <Button size="sm" variant="secondary" icon={Plus}>Small</Button><Button size="lg">Large</Button>
        </div>
      </Section>

      <Section title="Badges">
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {['critical', 'high', 'medium', 'low', 'info'].map((l) => <SeverityBadge key={l} level={l} />)}
          <Badge tone="success" dot>Optimal</Badge><DemoBadge />
        </div>
      </Section>

      <Section title="Cards, rings, tooltip, fields">
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 16 }}>
          <Card><CardHeader title="Farm Health Indicator" subtitle="Rule-based, not a model output" />
            <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
              <ProgressRing value={72} size={88}><span className="display num" style={{ fontSize: 24 }}>72</span></ProgressRing>
              <Tooltip text="Weighted formula over documented components."><Button variant="ghost" size="sm">How is this calculated?</Button></Tooltip>
            </div></Card>
          <Card><CardHeader title="Input fields" />
            <div style={{ display: 'grid', gap: 12 }}>
              <Field label="Farm name" hint="Shown across your dashboard" placeholder="Green Valley Farm" />
              <Field label="Email" error="Enter a valid email address" defaultValue="farmer@" />
            </div></Card>
        </div>
      </Section>

      <Section title="Loading, empty, error">
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 16 }}>
          <Card><div style={{ display: 'grid', gap: 10 }}><Skeleton width="40%" height={14} /><Skeleton height={40} /><Skeleton width="70%" height={14} /></div></Card>
          <Card><EmptyState title="No analyses yet" body="Run your first crop analysis to start building farm intelligence." action={<Button size="sm">Analyze crop</Button>} /></Card>
          <Card><ErrorState error={{ message: "We couldn't reach the AgriIntel server." }} onRetry={() => {}} /></Card>
        </div>
      </Section>
    </div>
  );
}
