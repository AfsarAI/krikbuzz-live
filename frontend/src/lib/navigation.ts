/**
 * Accepts only same-origin relative paths so `?next=` cannot be abused for open redirects.
 */
export function sanitizeNextPath(raw: string | null): string {
  if (
    !raw ||
    !raw.startsWith('/') ||
    raw.startsWith('//') ||
    raw.startsWith('/\\') ||
    // eslint-disable-next-line no-control-regex
    /[\x00-\x1f\x7f]/.test(raw)
  ) {
    return '/profile'
  }
  return raw
}
