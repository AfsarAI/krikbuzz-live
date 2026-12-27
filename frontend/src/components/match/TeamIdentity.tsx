import type { ReactNode } from 'react'
import {
  getTeamAccent,
  getTeamMonogram,
  resolveCountryCode,
  type VerifiedCountryCode,
} from '../../lib/teamIdentity'

function renderFlagSvg(code: VerifiedCountryCode): ReactNode {
  switch (code) {
    case 'IN':
      return (
        <svg viewBox="0 0 28 20" width="28" height="20" aria-hidden="true" className="team-flag-svg">
          <rect width="28" height="20" rx="2.5" fill="#138808" />
          <rect width="28" height="13.34" fill="#ffffff" />
          <rect width="28" height="6.67" fill="#ff9933" />
          <circle cx="14" cy="10" r="2.5" fill="none" stroke="#000080" strokeWidth="0.7" />
          <circle cx="14" cy="10" r="0.6" fill="#000080" />
        </svg>
      )
    case 'AU':
      return (
        <svg viewBox="0 0 28 20" width="28" height="20" aria-hidden="true" className="team-flag-svg">
          <rect width="28" height="20" rx="2.5" fill="#00008b" />
          {/* Canton */}
          <rect width="14" height="10" fill="#012169" />
          <path d="M0,0 L14,10 M14,0 L0,10" stroke="#ffffff" strokeWidth="2.1" />
          <path d="M0,0 L14,10 M14,0 L0,10" stroke="#c8102e" strokeWidth="0.9" />
          <path d="M7,0 V10 M0,5 H14" stroke="#ffffff" strokeWidth="3.2" />
          <path d="M7,0 V10 M0,5 H14" stroke="#c8102e" strokeWidth="1.6" />
          {/* Commonwealth Star & Southern Cross */}
          <circle cx="7" cy="15" r="1.5" fill="#ffffff" />
          <circle cx="21.5" cy="4.2" r="0.9" fill="#ffffff" />
          <circle cx="24.2" cy="8.2" r="0.9" fill="#ffffff" />
          <circle cx="21.2" cy="14.8" r="1.0" fill="#ffffff" />
          <circle cx="18.2" cy="9.4" r="0.85" fill="#ffffff" />
          <circle cx="22.8" cy="11" r="0.55" fill="#ffffff" />
        </svg>
      )
    case 'GB':
      return (
        <svg viewBox="0 0 28 20" width="28" height="20" aria-hidden="true" className="team-flag-svg">
          <rect width="28" height="20" rx="2.5" fill="#ffffff" />
          <path d="M14,0 V20 M0,10 H28" stroke="#ce1124" strokeWidth="3.8" />
        </svg>
      )
    case 'PK':
      return (
        <svg viewBox="0 0 28 20" width="28" height="20" aria-hidden="true" className="team-flag-svg">
          <rect width="28" height="20" rx="2.5" fill="#01411c" />
          <rect width="7" height="20" fill="#ffffff" />
          <circle cx="17.5" cy="10" r="4.8" fill="#ffffff" />
          <circle cx="18.8" cy="9.1" r="4.0" fill="#01411c" />
          <circle cx="20.4" cy="7.4" r="1.1" fill="#ffffff" />
        </svg>
      )
    case 'NZ':
      return (
        <svg viewBox="0 0 28 20" width="28" height="20" aria-hidden="true" className="team-flag-svg">
          <rect width="28" height="20" rx="2.5" fill="#00247d" />
          <rect width="14" height="10" fill="#012169" />
          <path d="M0,0 L14,10 M14,0 L0,10" stroke="#ffffff" strokeWidth="1.9" />
          <path d="M7,0 V10 M0,5 H14" stroke="#ffffff" strokeWidth="3" />
          <path d="M7,0 V10 M0,5 H14" stroke="#c8102e" strokeWidth="1.5" />
          <circle cx="21.5" cy="4.5" r="1.0" fill="#cc142b" stroke="#fff" strokeWidth="0.4" />
          <circle cx="24" cy="8.2" r="1.0" fill="#cc142b" stroke="#fff" strokeWidth="0.4" />
          <circle cx="21.2" cy="15" r="1.1" fill="#cc142b" stroke="#fff" strokeWidth="0.4" />
          <circle cx="18.4" cy="9.2" r="0.9" fill="#cc142b" stroke="#fff" strokeWidth="0.4" />
        </svg>
      )
    case 'ZA':
      return (
        <svg viewBox="0 0 28 20" width="28" height="20" aria-hidden="true" className="team-flag-svg">
          <rect width="28" height="20" rx="2.5" fill="#002395" />
          <rect width="28" height="10" fill="#de3831" />
          <path d="M0,0 L12,10 L0,20" fill="#000000" />
          <path d="M0,0 L12,10 L0,20 M12,10 H28" fill="none" stroke="#ffffff" strokeWidth="5.2" />
          <path d="M0,0 L12,10 L0,20 M12,10 H28" fill="none" stroke="#007a4d" strokeWidth="3.2" />
        </svg>
      )
    case 'LK':
      return (
        <svg viewBox="0 0 28 20" width="28" height="20" aria-hidden="true" className="team-flag-svg">
          <rect width="28" height="20" rx="2.5" fill="#ffbe29" />
          <rect x="2" y="2" width="4" height="16" fill="#00534e" />
          <rect x="6" y="2" width="4" height="16" fill="#eb7400" />
          <rect x="11.5" y="2" width="14.5" height="16" fill="#8d153a" />
        </svg>
      )
    case 'BD':
      return (
        <svg viewBox="0 0 28 20" width="28" height="20" aria-hidden="true" className="team-flag-svg">
          <rect width="28" height="20" rx="2.5" fill="#006a4e" />
          <circle cx="12.5" cy="10" r="5.2" fill="#f42a41" />
        </svg>
      )
    case 'AF':
      return (
        <svg viewBox="0 0 28 20" width="28" height="20" aria-hidden="true" className="team-flag-svg">
          <rect width="9.34" height="20" fill="#000000" />
          <rect x="9.34" width="9.34" height="20" fill="#bf0000" />
          <rect x="18.68" width="9.32" height="20" fill="#009900" />
        </svg>
      )
  }
}

interface TeamFlagProps {
  teamName: string
  size?: 'sm' | 'md' | 'lg'
}

export function TeamFlag({ teamName, size = 'md' }: TeamFlagProps) {
  const code = resolveCountryCode(teamName)
  const accent = getTeamAccent(teamName)
  const sizeClass = `team-flag-badge team-flag-${size}`

  if (code) {
    return (
      <span className={sizeClass} title={`${teamName} (${code})`}>
        {renderFlagSvg(code)}
      </span>
    )
  }

  return (
    <span
      className={`${sizeClass} team-monogram-badge`}
      style={{
        background: `linear-gradient(135deg, ${accent.primary}, #0b1f15)`,
        borderColor: accent.secondary,
        color: accent.text,
      }}
      title={teamName}
      aria-hidden="true"
    >
      {getTeamMonogram(teamName)}
    </span>
  )
}

interface TeamIdentityProps {
  teamName: string
  roleLabel?: string
  score?: string
  overs?: string
  size?: 'sm' | 'md' | 'lg'
  align?: 'left' | 'right'
  isDemo?: boolean
}

export function TeamIdentity({
  teamName,
  roleLabel,
  score,
  overs,
  size = 'md',
  align = 'left',
  isDemo = false,
}: TeamIdentityProps) {
  return (
    <div className={`team-identity team-identity-${align}`}>
      <TeamFlag teamName={teamName} size={size} />
      <div className="team-identity-text">
        <div className="team-identity-name-row">
          <span className="team-identity-name">{teamName}</span>
          {roleLabel && <span className="team-role-pill">{roleLabel}</span>}
          {isDemo && <span className="team-demo-tag">SIM</span>}
        </div>
        {score && (
          <div className="team-identity-score mono">
            <strong>{score}</strong>
            {overs && <span className="team-identity-overs"> ({overs} ov)</span>}
          </div>
        )}
      </div>
    </div>
  )
}
