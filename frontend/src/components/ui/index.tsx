/**
 * The ROSPIN instrument kit: one surface, one button pair, one radius scale.
 *
 * Everything the workspace renders is built from these primitives so the
 * mission-control language stays consistent across all seven panels.
 */

import {
  forwardRef,
  useEffect,
  useId,
  useMemo,
  useRef,
} from 'react'
import type {
  ButtonHTMLAttributes,
  InputHTMLAttributes,
  PointerEventHandler,
  ReactNode,
  SelectHTMLAttributes,
  TextareaHTMLAttributes,
} from 'react'

import { ChevronDown, LoaderCircle, X } from 'lucide-react'

import { prefersReducedMotion } from '../../lib/scene-director'

export function cx(...values: Array<string | false | null | undefined>): string {
  return values.filter(Boolean).join(' ')
}

/* ------------------------------------------------------------------ *
 * Button
 * ------------------------------------------------------------------ */

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger'
type ButtonSize = 'sm' | 'md'

const BUTTON_VARIANT: Record<ButtonVariant, string> = {
  // Solar gold marks the one decision on a panel.
  primary:
    'bg-solar text-void font-semibold hover:bg-[#ffc65e] active:bg-[#e3a535] shadow-[0_10px_28px_-14px_rgba(245,179,60,0.9)]',
  secondary:
    'glass text-ink hover:bg-white/[0.07] hover:border-white/20 active:bg-white/[0.04]',
  ghost: 'text-ink-2 hover:text-ink hover:bg-white/[0.05] active:bg-white/[0.03]',
  danger:
    'border border-bad/35 bg-bad/10 text-bad hover:bg-bad/20 hover:border-bad/55 active:bg-bad/15',
}

const BUTTON_SIZE: Record<ButtonSize, string> = {
  sm: 'h-9 min-h-9 px-3 text-[0.78rem] gap-1.5',
  md: 'h-11 min-h-11 px-4 text-[0.85rem] gap-2',
}

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
  size?: ButtonSize
  loading?: boolean
  icon?: ReactNode
  iconRight?: ReactNode
  block?: boolean
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  function Button(
    {
      variant = 'secondary',
      size = 'md',
      loading = false,
      icon,
      iconRight,
      block = false,
      className,
      children,
      disabled,
      type = 'button',
      ...rest
    },
    ref,
  ) {
    return (
      <button
        ref={ref}
        type={type}
        disabled={disabled || loading}
        className={cx(
          'inline-flex items-center justify-center rounded-[10px] border border-transparent',
          'transition-[background-color,border-color,transform,color] duration-150 ease-out',
          'hover:-translate-y-px active:translate-y-0 disabled:pointer-events-none disabled:opacity-45',
          BUTTON_SIZE[size],
          BUTTON_VARIANT[variant],
          block && 'w-full',
          className,
        )}
        {...rest}
      >
        {loading ? (
          <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
        ) : (
          icon
        )}
        {children}
        {iconRight}
      </button>
    )
  },
)

/* ------------------------------------------------------------------ *
 * Surfaces
 * ------------------------------------------------------------------ */

/**
 * Pointer-tilt for interactive cards. Writes CSS custom properties so the
 * transform itself lives in `index.css` (`.tilt-card`) and disappears entirely
 * for reduced-motion visitors.
 */
function useTiltProps(enabled: boolean) {
  return useMemo<{
    onPointerMove?: PointerEventHandler<HTMLElement>
    onPointerLeave?: PointerEventHandler<HTMLElement>
  }>(() => {
    if (!enabled || prefersReducedMotion()) return {}
    return {
      onPointerMove: (event) => {
        const node = event.currentTarget as HTMLElement
        const rect = node.getBoundingClientRect()
        if (rect.width === 0 || rect.height === 0) return
        const px = (event.clientX - rect.left) / rect.width - 0.5
        const py = (event.clientY - rect.top) / rect.height - 0.5
        node.style.setProperty('--tilt-x', `${(-py * 2.4).toFixed(2)}deg`)
        node.style.setProperty('--tilt-y', `${(px * 2.8).toFixed(2)}deg`)
      },
      onPointerLeave: (event) => {
        const node = event.currentTarget as HTMLElement
        node.style.setProperty('--tilt-x', '0deg')
        node.style.setProperty('--tilt-y', '0deg')
      },
    }
  }, [enabled])
}

export function Card({
  children,
  className,
  interactive = false,
  as: Tag = 'div',
}: {
  children: ReactNode
  className?: string
  interactive?: boolean
  as?: 'div' | 'article' | 'li' | 'section'
}) {
  const tiltProps = useTiltProps(interactive)

  return (
    <Tag
      {...tiltProps}
      className={cx(
        'glass rounded-[14px]',
        interactive &&
          'tilt-card hover:border-orb/30 hover:bg-white/[0.05]',
        className,
      )}
    >
      {children}
    </Tag>
  )
}

export function Panel({
  title,
  description,
  actions,
  children,
  className,
  id,
}: {
  title: ReactNode
  description?: ReactNode
  actions?: ReactNode
  children: ReactNode
  className?: string
  id?: string
}) {
  return (
    <section
      id={id}
      aria-labelledby={id ? `${id}-title` : undefined}
      className={cx('glass rounded-[18px] p-5 sm:p-6', className)}
    >
      <header className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2
            id={id ? `${id}-title` : undefined}
            className="text-[1.02rem] font-semibold tracking-[-0.01em] text-ink"
          >
            {title}
          </h2>
          {description ? (
            <p className="mt-1.5 max-w-[62ch] text-[0.82rem] leading-relaxed text-ink-2">
              {description}
            </p>
          ) : null}
        </div>
        {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
      </header>
      {children}
    </section>
  )
}

/* ------------------------------------------------------------------ *
 * Telemetry readouts
 * ------------------------------------------------------------------ */

export function Telemetry({
  label,
  value,
  tone = 'default',
  className,
}: {
  label: string
  value: ReactNode
  tone?: 'default' | 'live' | 'solar'
  className?: string
}) {
  const toneClass =
    tone === 'live' ? 'text-orb' : tone === 'solar' ? 'text-solar' : 'text-ink'
  return (
    <div className={cx('flex flex-col gap-1', className)}>
      <span className="telemetry">{label}</span>
      <span className={cx('font-mono text-[0.95rem] tabular-nums', toneClass)}>
        {value}
      </span>
    </div>
  )
}

export function Stat({
  label,
  value,
  unit,
  hint,
  tone = 'default',
}: {
  label: string
  value: ReactNode
  unit?: string
  hint?: ReactNode
  tone?: 'default' | 'live' | 'solar'
}) {
  const toneClass =
    tone === 'live' ? 'text-orb' : tone === 'solar' ? 'text-solar' : 'text-ink'
  return (
    <div className="glass rounded-[14px] px-4 py-3.5">
      <span className="telemetry">{label}</span>
      <div className="mt-1.5 flex items-baseline gap-1.5">
        <span
          className={cx(
            'font-mono text-[1.65rem] leading-none tabular-nums',
            toneClass,
          )}
        >
          {value}
        </span>
        {unit ? (
          <span className="font-mono text-[0.7rem] tracking-[0.1em] text-ink-3">
            {unit}
          </span>
        ) : null}
      </div>
      {hint ? (
        <p className="mt-1.5 text-[0.72rem] leading-snug text-ink-3">{hint}</p>
      ) : null}
    </div>
  )
}

export type PillTone = 'ok' | 'warn' | 'bad' | 'live' | 'idle' | 'solar'

const PILL_TONE: Record<PillTone, string> = {
  ok: 'text-ok border-ok/30 bg-ok/10',
  warn: 'text-solar border-solar/30 bg-solar/10',
  bad: 'text-bad border-bad/30 bg-bad/10',
  live: 'text-orb border-orb/30 bg-orb/10',
  solar: 'text-solar border-solar/35 bg-solar/10',
  idle: 'text-ink-2 border-white/10 bg-white/[0.04]',
}

export function Pill({
  children,
  tone = 'idle',
  dot = false,
  className,
}: {
  children: ReactNode
  tone?: PillTone
  dot?: boolean
  className?: string
}) {
  return (
    <span
      className={cx(
        'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1',
        'font-mono text-[0.62rem] tracking-[0.14em] uppercase tabular-nums',
        PILL_TONE[tone],
        className,
      )}
    >
      {dot ? (
        <span className="relative inline-flex size-1.5">
          <span className="absolute inset-0 rounded-full bg-current opacity-70 pulse-ring" />
          <span className="relative inline-flex size-1.5 rounded-full bg-current" />
        </span>
      ) : null}
      {children}
    </span>
  )
}

/* ------------------------------------------------------------------ *
 * Form fields
 * ------------------------------------------------------------------ */

const FIELD_BASE =
  'w-full rounded-[10px] border border-white/10 bg-white/[0.03] px-3 text-[0.86rem] text-ink ' +
  'placeholder:text-ink-3/70 transition-colors duration-150 ' +
  'hover:border-white/16 focus:border-orb/50 focus:bg-white/[0.05] focus:outline-none ' +
  'aria-[invalid=true]:border-bad/60'

export interface FieldWrapProps {
  label: ReactNode
  htmlFor: string
  hint?: ReactNode
  error?: string | null
  children: ReactNode
  className?: string
}

export function Field({
  label,
  htmlFor,
  hint,
  error,
  children,
  className,
}: FieldWrapProps) {
  return (
    <div className={cx('flex flex-col gap-1.5', className)}>
      <label
        htmlFor={htmlFor}
        className="text-[0.72rem] font-medium tracking-[0.02em] text-ink-2"
      >
        {label}
      </label>
      {children}
      {error ? (
        <p
          id={`${htmlFor}-error`}
          className="text-[0.72rem] leading-snug text-bad"
          role="alert"
        >
          {error}
        </p>
      ) : hint ? (
        <p id={`${htmlFor}-hint`} className="text-[0.72rem] leading-snug text-ink-3">
          {hint}
        </p>
      ) : null}
    </div>
  )
}

export interface TextInputProps extends InputHTMLAttributes<HTMLInputElement> {
  label: ReactNode
  hint?: ReactNode
  error?: string | null
}

export const TextInput = forwardRef<HTMLInputElement, TextInputProps>(
  function TextInput({ label, hint, error, className, id, ...rest }, ref) {
    const generated = useId()
    const inputId = id ?? generated
    return (
      <Field label={label} htmlFor={inputId} hint={hint} error={error}>
        <input
          ref={ref}
          id={inputId}
          aria-invalid={error ? true : undefined}
          aria-describedby={
            error ? `${inputId}-error` : hint ? `${inputId}-hint` : undefined
          }
          className={cx(FIELD_BASE, 'h-11', className)}
          {...rest}
        />
      </Field>
    )
  },
)

export interface TextAreaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label: ReactNode
  hint?: ReactNode
  error?: string | null
}

export const TextArea = forwardRef<HTMLTextAreaElement, TextAreaProps>(
  function TextArea({ label, hint, error, className, id, ...rest }, ref) {
    const generated = useId()
    const inputId = id ?? generated
    return (
      <Field label={label} htmlFor={inputId} hint={hint} error={error}>
        <textarea
          ref={ref}
          id={inputId}
          aria-invalid={error ? true : undefined}
          aria-describedby={
            error ? `${inputId}-error` : hint ? `${inputId}-hint` : undefined
          }
          className={cx(FIELD_BASE, 'min-h-[92px] resize-y py-2.5', className)}
          {...rest}
        />
      </Field>
    )
  },
)

export interface SelectOption {
  value: string
  label: string
}

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label: ReactNode
  options: SelectOption[]
  hint?: ReactNode
  error?: string | null
}

export const Select = forwardRef<HTMLSelectElement, SelectProps>(function Select(
  { label, options, hint, error, className, id, ...rest },
  ref,
) {
  const generated = useId()
  const inputId = id ?? generated
  return (
    <Field label={label} htmlFor={inputId} hint={hint} error={error}>
      <div className="relative">
        <select
          ref={ref}
          id={inputId}
          aria-invalid={error ? true : undefined}
          aria-describedby={
            error ? `${inputId}-error` : hint ? `${inputId}-hint` : undefined
          }
          className={cx(
            FIELD_BASE,
            'h-11 cursor-pointer appearance-none pr-9',
            className,
          )}
          {...rest}
        >
          {options.map((option) => (
            <option
              key={option.value}
              value={option.value}
              className="bg-void-2 text-ink"
            >
              {option.label}
            </option>
          ))}
        </select>
        <ChevronDown
          className="pointer-events-none absolute right-3 top-1/2 size-4 -translate-y-1/2 text-ink-3"
          aria-hidden="true"
        />
      </div>
    </Field>
  )
})

export function Checkbox({
  label,
  hint,
  id,
  className,
  ...rest
}: InputHTMLAttributes<HTMLInputElement> & { label: ReactNode; hint?: ReactNode }) {
  const generated = useId()
  const inputId = id ?? generated
  return (
    <label
      htmlFor={inputId}
      className={cx(
        'flex cursor-pointer items-start gap-2.5 rounded-[10px] border border-white/8 bg-white/[0.02] px-3 py-2.5',
        'transition-colors hover:border-white/16 hover:bg-white/[0.04]',
        className,
      )}
    >
      <input
        id={inputId}
        type="checkbox"
        className="mt-0.5 size-4 shrink-0 cursor-pointer appearance-none rounded-[4px] border border-white/25 bg-white/[0.03] checked:border-orb checked:bg-orb focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-orb"
        {...rest}
      />
      <span className="min-w-0">
        <span className="block text-[0.8rem] leading-snug text-ink">{label}</span>
        {hint ? (
          <span className="mt-0.5 block text-[0.72rem] leading-snug text-ink-3">
            {hint}
          </span>
        ) : null}
      </span>
    </label>
  )
}

/* ------------------------------------------------------------------ *
 * Feedback
 * ------------------------------------------------------------------ */

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-2.5 py-6 text-ink-3" role="status">
      <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
      <span className="font-mono text-[0.72rem] tracking-[0.12em] uppercase">
        {label ?? 'Se încarcă'}
      </span>
    </div>
  )
}

export function EmptyState({
  title,
  body,
  action,
  icon,
}: {
  title: string
  body?: string
  action?: ReactNode
  icon?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-[14px] border border-dashed border-white/10 px-6 py-10 text-center">
      {icon ? <div className="text-ink-3">{icon}</div> : null}
      <div>
        <p className="text-[0.9rem] font-medium text-ink">{title}</p>
        {body ? (
          <p className="mx-auto mt-1 max-w-[46ch] text-[0.8rem] leading-relaxed text-ink-2">
            {body}
          </p>
        ) : null}
      </div>
      {action}
    </div>
  )
}

export function ErrorNote({ message }: { message: string }) {
  return (
    <p
      className="whitespace-pre-line rounded-[10px] border border-bad/30 bg-bad/8 px-3 py-2 text-[0.78rem] leading-relaxed text-bad"
      role="alert"
    >
      {message}
    </p>
  )
}

export function Notice({ children }: { children: ReactNode }) {
  return (
    <p className="rounded-[10px] border border-solar/25 bg-solar/8 px-3 py-2 text-[0.76rem] leading-relaxed text-solar/90">
      {children}
    </p>
  )
}

/* ------------------------------------------------------------------ *
 * Tabs (segmented control)
 * ------------------------------------------------------------------ */

export function Tabs<T extends string>({
  value,
  onChange,
  options,
  label,
  className,
}: {
  value: T
  onChange: (value: T) => void
  options: Array<{ value: T; label: string }>
  label: string
  className?: string
}) {
  return (
    <div
      role="tablist"
      aria-label={label}
      className={cx(
        'inline-flex flex-wrap gap-1 rounded-full border border-white/8 bg-white/[0.02] p-1',
        className,
      )}
    >
      {options.map((option) => {
        const active = option.value === value
        return (
          <button
            key={option.value}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(option.value)}
            className={cx(
              'rounded-full px-3.5 py-1.5 text-[0.76rem] font-medium transition-colors duration-150',
              active
                ? 'bg-orb/15 text-orb'
                : 'text-ink-2 hover:bg-white/[0.05] hover:text-ink',
            )}
          >
            {option.label}
          </button>
        )
      })}
    </div>
  )
}

/* ------------------------------------------------------------------ *
 * Modal
 * ------------------------------------------------------------------ */

export function Modal({
  open,
  onClose,
  title,
  children,
  footer,
  width = 'md',
}: {
  open: boolean
  onClose: () => void
  title: string
  children: ReactNode
  footer?: ReactNode
  width?: 'sm' | 'md' | 'lg'
}) {
  const panelRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKeyDown)
    const previous = document.activeElement as HTMLElement | null
    panelRef.current?.focus()
    const prevBodyOverflow = document.body.style.overflow
    const prevHtmlOverflow = document.documentElement.style.overflow
    document.body.style.overflow = 'hidden'
    document.documentElement.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.body.style.overflow = prevBodyOverflow
      document.documentElement.style.overflow = prevHtmlOverflow
      previous?.focus?.()
    }
  }, [open, onClose])

  if (!open) return null

  const widthClass =
    width === 'sm' ? 'max-w-md' : width === 'lg' ? 'max-w-3xl' : 'max-w-xl'

  return (
    <div
      data-lenis-prevent
      className="fixed inset-0 z-[70] flex items-end justify-center p-0 sm:items-center sm:p-6"
    >
      <button
        type="button"
        aria-label="Close"
        onClick={onClose}
        className="absolute inset-0 cursor-default bg-void/80 backdrop-blur-sm"
      />
      <div
        ref={panelRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={cx(
          'glass-solid relative z-10 w-full overflow-hidden rounded-t-[20px] sm:rounded-[18px]',
          'shadow-[0_40px_120px_-30px_rgba(0,0,0,0.9)]',
          widthClass,
        )}
      >
        <header className="flex items-center justify-between gap-4 border-b border-white/8 px-5 py-3.5">
          <h2 className="text-[0.95rem] font-semibold text-ink">{title}</h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1.5 text-ink-3 transition-colors hover:bg-white/[0.06] hover:text-ink"
            aria-label="Close"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        </header>
        <div className="max-h-[min(70vh,40rem)] overflow-y-auto overscroll-contain px-5 py-4">
          {children}
        </div>
        {footer ? (
          <footer className="flex flex-wrap justify-end gap-2 border-t border-white/8 bg-white/[0.015] px-5 py-3.5">
            {footer}
          </footer>
        ) : null}
      </div>
    </div>
  )
}
