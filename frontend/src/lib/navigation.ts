/**
 * Accepts only same-origin relative paths so `?next=` cannot be abused for open redirects.
 */
export function sanitizeNextPath(raw: string | null): string {
  if (!raw || !raw.startsWith('/') || raw.startsWith('//')) {
    return '/profile'
  }
  return raw
}
