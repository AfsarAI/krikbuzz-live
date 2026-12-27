import { useState } from 'react'
import { getTeamAccent } from '../../lib/teamIdentity'

export type PlayerRoleHint = 'batter' | 'bowler' | 'keeper' | 'allrounder'

interface PlayerAvatarProps {
  name: string
  teamName: string
  portraitUrl?: string | null
  role?: PlayerRoleHint
  size?: 'sm' | 'md' | 'lg'
  isActive?: boolean
  isStriker?: boolean
}

function getInitials(name: string): string {
  const tokens = name
    .replace(/\./g, ' ')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
  if (tokens.length === 0) return '?'
  if (tokens.length === 1) return tokens[0].slice(0, 2).toUpperCase()
  return `${tokens[0][0]}${tokens[tokens.length - 1][0]}`.toUpperCase()
}

export function PlayerAvatar({
  name,
  teamName,
  portraitUrl = null,
  role = 'batter',
  size = 'md',
  isActive = false,
  isStriker = false,
}: PlayerAvatarProps) {
  const [imageFailed, setImageFailed] = useState(false)
  const accent = getTeamAccent(teamName)
  const initials = getInitials(name)
  const showImage = Boolean(portraitUrl) && !imageFailed

  return (
    <span
      className={`player-avatar player-avatar-${size}${isActive ? ' player-avatar-active' : ''}${
        role === 'bowler' ? ' player-avatar-bowler' : ''
      }`}
      style={{
        background: `linear-gradient(145deg, ${accent.primary} 0%, #0d2318 100%)`,
        borderColor: isStriker
          ? 'var(--cricket-four)'
          : isActive
            ? 'var(--accent-emerald-bright)'
            : `${accent.secondary}88`,
      }}
      title={
        showImage
          ? name
          : `${name} — initials avatar (no licensed portrait URL stored)`
      }
      aria-hidden="true"
    >
      {showImage ? (
        <img
          src={portraitUrl!}
          alt=""
          className="player-avatar-img"
          loading="lazy"
          onError={() => setImageFailed(true)}
        />
      ) : (
        <span className="player-avatar-initials" style={{ color: accent.text }}>
          {initials}
        </span>
      )}
      {isStriker && <span className="player-avatar-strike-pip" />}
    </span>
  )
}
