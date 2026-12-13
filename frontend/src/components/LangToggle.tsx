import { useLang } from '../state/lang'
import { cx } from './ui'

const LANGS = ['ro', 'en'] as const

export function LangToggle({ className }: { className?: string }) {
  const { lang, setLang } = useLang()
  return (
    <div
      className={cx(
        'inline-flex items-center rounded-full border border-white/10 bg-white/[0.03] p-0.5',
        className,
      )}
      role="group"
      aria-label="Language"
    >
      {LANGS.map((code) => {
        const active = lang === code
        return (
          <button
            key={code}
            type="button"
            onClick={() => setLang(code)}
            aria-pressed={active}
            className={cx(
              'rounded-full px-2.5 py-1 font-mono text-[0.62rem] tracking-[0.14em] uppercase transition-colors duration-150',
              active
                ? 'bg-orb/15 text-orb'
                : 'text-ink-3 hover:bg-white/[0.05] hover:text-ink',
            )}
          >
            {code}
          </button>
        )
      })}
    </div>
  )
}
