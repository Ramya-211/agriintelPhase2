export default function Logo({ size = 30, withWord = true, light = false }) {
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 10 }}>
      <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
        <path d="M16 29C8 25 4 18.5 5 6c9 0 15 4 14.5 12.5-.2 3.6-1.6 6.5-3.5 10.5Z" fill={light ? '#fff' : 'var(--forest-2)'} />
        <path d="M16 28c0-7 2-12 7-16" stroke={light ? 'var(--forest-2)' : '#fff'} strokeWidth="1.8" strokeLinecap="round" fill="none" />
        <path d="M23 6c3 0 5 1.5 5 4.5C25 11 23.500 9 23 6Z" fill={light ? '#7fd4a1' : 'var(--forest-pill)'} />
      </svg>
      {withWord && <span style={{ fontSize: 19, fontWeight: 700, letterSpacing: '-0.02em', color: light ? '#fff' : 'var(--forest)' }}>AgriIntel <span style={{ fontWeight: 600 }}>AI</span></span>}
    </span>
  );
}
