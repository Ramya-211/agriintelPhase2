/** Backend references (e.g. "/api/history/12") → in-app routes. Unknown references return null so we never render a dead link. */
export function appLink(href) {
  if (!href) return null;
  let m;
  if ((m = href.match(/^\/api\/history\/(\d+)$/))) return `/app/history/${m[1]}`;
  if (href === '/api/weather') return '/app/weather';
  if (href === '/api/alerts') return '/app/alerts';
  if (href === '/api/farm') return '/app/profile';
  if (href === '/api/crops/analyze') return '/app/crop';
  if (href === '/api/yield/analyze') return '/app/yield';
  if (href === '/api/fertilizer/analyze') return '/app/soil';
  return null;
}
