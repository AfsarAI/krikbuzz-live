export type VerifiedCountryCode =
  | 'IN'
  | 'AU'
  | 'GB'
  | 'PK'
  | 'NZ'
  | 'ZA'
  | 'LK'
  | 'BD'
  | 'AF'

const COUNTRY_PATTERNS: Array<{ code: VerifiedCountryCode; regex: RegExp }> = [
  { code: 'IN', regex: /^(ind|india)(\s|$|-)/i },
  { code: 'AU', regex: /^(aus|australia)(\s|$|-)/i },
  { code: 'GB', regex: /^(eng|england)(\s|$|-)/i },
  { code: 'PK', regex: /^(pak|pakistan)(\s|$|-)/i },
  { code: 'NZ', regex: /^(nz|nzl|new\s+zealand)(\s|$|-)/i },
  { code: 'ZA', regex: /^(sa|rsa|south\s+africa)(\s|$|-)/i },
  { code: 'LK', regex: /^(sl|sri\s+lanka)(\s|$|-)/i },
  { code: 'BD', regex: /^(ban|bangladesh)(\s|$|-)/i },
  { code: 'AF', regex: /^(afg|afghanistan)(\s|$|-)/i },
]

const TEAM_ACCENTS: Record<
  VerifiedCountryCode,
  { primary: string; secondary: string; text: string }
> = {
  IN: { primary: '#1d4ed8', secondary: '#f97316', text: '#dbeafe' },
  AU: { primary: '#ca8a04', secondary: '#15803d', text: '#fef9c3' },
  GB: { primary: '#1e3a8a', secondary: '#dc2626', text: '#fee2e2' },
  PK: { primary: '#15803d', secondary: '#4ade80', text: '#dcfce7' },
  NZ: { primary: '#1f2937', secondary: '#9ca3af', text: '#f3f4f6' },
  ZA: { primary: '#166534', secondary: '#eab308', text: '#fef3c7' },
  LK: { primary: '#1e40af', secondary: '#eab308', text: '#fef3c7' },
  BD: { primary: '#065f46', secondary: '#dc2626', text: '#d1fae5' },
  AF: { primary: '#1d4ed8', secondary: '#dc2626', text: '#dbeafe' },
}

export function resolveCountryCode(teamName: string): VerifiedCountryCode | null {
  const cleaned = teamName.trim()
  if (!cleaned) return null
  for (const entry of COUNTRY_PATTERNS) {
    if (entry.regex.test(cleaned)) {
      return entry.code
    }
  }
  return null
}

export function getTeamAccent(teamName: string): {
  primary: string
  secondary: string
  text: string
} {
  const code = resolveCountryCode(teamName)
  if (code) return TEAM_ACCENTS[code]
  return { primary: '#14532d', secondary: '#22c55e', text: '#dcfce7' }
}

export function getTeamMonogram(teamName: string): string {
  const parts = teamName
    .trim()
    .split(/\s+/)
    .filter((p) => p && p.toUpperCase() !== 'XI')
  if (parts.length === 0) return 'TM'
  if (parts.length === 1) return parts[0].slice(0, 3).toUpperCase()
  return parts
    .slice(0, 3)
    .map((p) => p[0])
    .join('')
    .toUpperCase()
}
