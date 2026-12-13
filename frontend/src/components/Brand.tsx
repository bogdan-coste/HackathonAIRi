/** The ROSPIN mark: an orbital ellipse with the satellite on it. */

import { cx } from './ui'

export function BrandMark({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 40 40"
      fill="none"
      aria-hidden="true"
      className={cx('shrink-0', className)}
    >
      <circle
        cx="20"
        cy="20"
        r="17.2"
        stroke="rgba(255,255,255,0.16)"
        strokeWidth="1.1"
      />
      <ellipse
        cx="20"
        cy="20"
        rx="16"
        ry="6.6"
        transform="rotate(-28 20 20)"
        stroke="#46e4f5"
        strokeWidth="1.6"
        strokeOpacity="0.85"
      />
      <circle cx="20" cy="20" r="4.2" fill="#e8edf4" />
      <circle cx="31.2" cy="13.6" r="2.5" fill="#f5b33c" />
    </svg>
  )
}

export function Wordmark({ compact = false }: { compact?: boolean }) {
  return (
    <span className="flex items-center gap-2.5">
      <BrandMark className={compact ? 'size-7' : 'size-8'} />
      <span className="flex flex-col leading-none">
        <span className="text-[0.95rem] font-semibold tracking-[0.16em] text-ink">
          ROSPIN
        </span>
        {!compact ? (
          <span className="mt-1 font-mono text-[0.55rem] tracking-[0.24em] text-ink-3 uppercase">
            Mission control
          </span>
        ) : null}
      </span>
    </span>
  )
}
