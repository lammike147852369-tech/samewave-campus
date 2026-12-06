/**
 * Email addresses typed with a Chinese or Japanese keyboard often contain full-width characters
 * (＠ ． ｆｄｙ) or the ideographic full stop 。. Convert them before any check, the same way the
 * server does (server/core.py, Campus.email), so the box shows exactly what will be sent.
 */
export function normalizeEmail(raw: string): string {
  return raw.normalize('NFKC').replace(/[。｡]/g, '.').replace(/\s+/g, '').toLowerCase();
}

export type EmailProblem = {kind: 'format'} | {kind: 'domain'; domains: string[]};

/** Mirrors the server's rules; the server still checks again and has the final word. */
export function emailProblem(email: string, domains: string[]): EmailProblem | null {
  if (email.length > 254 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return {kind: 'format'};
  const domain = email.slice(email.lastIndexOf('@') + 1);
  if (domains.length && !domains.includes(domain)) return {kind: 'domain', domains};
  return null;
}
