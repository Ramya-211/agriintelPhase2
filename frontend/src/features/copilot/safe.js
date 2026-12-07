/** Safety helpers for rendering model output and citations. */
export const safeUrl = (u) => { try { const x = new URL(u); return x.protocol === 'https:' || x.protocol === 'http:' ? x.href : null; } catch { return null; } };
/** Only same-app routes are ever linked from a source (never an arbitrary href from the server). */
export const appRoute = (h) => (typeof h === 'string' && /^\/app\/[a-z0-9/_?=&.-]*$/i.test(h) ? h : null);
export const uuid = () => (globalThis.crypto?.randomUUID ? globalThis.crypto.randomUUID()
  : 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => { const r = (Math.random() * 16) | 0; return (c === 'x' ? r : (r & 3) | 8).toString(16); }));
/** [S1] markers become same-page "#src-S1" links that the renderer turns into citation chips. */
export const withCitationLinks = (text) => text.replace(/\[(S\d+)\]/g, '[$1](#src-$1)');
