/**
 * Slide-over comms drawer.
 *
 * Authenticated with the session bearer token and posting to `POST /chat`,
 * exactly like the Streamlit widgets. Sending a message fires a scan pulse so
 * the rocket in the backdrop answers the user.
 */

import { useEffect, useRef, useState } from 'react'
import { ArrowUpRight, MessageSquare, RefreshCw, Send, X } from 'lucide-react'

import { chat } from '../lib/api'
import type { ChatTurn } from '../lib/types'
import { useLang } from '../state/lang'
import { useSession } from '../state/session'
import { errorMessage } from '../lib/useResource'
import { sceneChannels } from '../lib/scene-director'
import { Button, Pill, Spinner, cx } from './ui'

const MAX_CONTEXT = 20
const MAX_VISIBLE = 40

export function ChatDrawer() {
  const { t, lang } = useLang()
  const { token } = useSession()
  const [open, setOpen] = useState(false)
  const [messages, setMessages] = useState<ChatTurn[]>([])
  const [draft, setDraft] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [mode, setMode] = useState<'llm' | 'fallback' | null>(null)

  const listRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  // Seed the greeting once, in the active language.
  useEffect(() => {
    setMessages((current) =>
      current.length === 0
        ? [{ role: 'assistant', content: t('chat_welcome') }]
        : current,
    )
    // Only re-seed when the language changes and the thread is untouched.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lang])

  useEffect(() => {
    if (!open || !token) return
    let cancelled = false
    chat
      .status(token)
      .then((status) => {
        if (!cancelled) setMode(status.mode)
      })
      .catch(() => {
        if (!cancelled) setMode(null)
      })
    return () => {
      cancelled = true
    }
  }, [open, token])

  useEffect(() => {
    if (!open) return
    const node = listRef.current
    if (node) node.scrollTop = node.scrollHeight
  }, [messages, open, pending])

  useEffect(() => {
    if (!open) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('keydown', onKeyDown)
    window.setTimeout(() => inputRef.current?.focus(), 120)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [open])

  const send = async () => {
    const text = draft.trim()
    if (!text || !token || pending) return

    const next: ChatTurn[] = [...messages, { role: 'user', content: text }]
    setMessages(next)
    setDraft('')
    setPending(true)
    setError(null)
    sceneChannels.firePulse('chat')

    try {
      const reply = await chat.send(token, next.slice(-MAX_CONTEXT))
      setMessages((current) => [
        ...current,
        {
          role: 'assistant',
          content: reply.reply.trim() || t('chat_error'),
        },
      ])
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setPending(false)
    }
  }

  return (
    <>
      {/* Floating action button */}
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label={t('chat_fab_help')}
        title={t('chat_fab_help')}
        className={cx(
          'fixed right-4 bottom-4 z-50 grid size-13 place-items-center rounded-full border border-white/12 sm:right-5 sm:bottom-5',
          'bg-void-2/90 text-orb shadow-[0_18px_50px_-12px_rgba(0,0,0,0.85)] backdrop-blur-xl',
          'transition-transform duration-150 hover:-translate-y-0.5 active:translate-y-0',
          open && 'pointer-events-none opacity-0',
        )}
      >
        <span className="absolute inset-0 rounded-full border border-orb/30 pulse-ring" />
        <MessageSquare className="size-5" aria-hidden="true" />
      </button>

      {/* Slide-over panel */}
      <div
        className={cx(
          'fixed inset-0 z-[60] transition-opacity duration-200',
          open ? 'opacity-100' : 'pointer-events-none opacity-0',
        )}
        aria-hidden={!open}
      >
        <button
          type="button"
          tabIndex={open ? 0 : -1}
          aria-label={t('chat_close')}
          onClick={() => setOpen(false)}
          className="absolute inset-0 cursor-default bg-void/60 backdrop-blur-[2px]"
        />

        <aside
          role="dialog"
          aria-modal={open}
          aria-label={t('chat_title')}
          className={cx(
            'glass-solid absolute inset-y-0 right-0 flex w-full max-w-[26rem] flex-col',
            'border-l border-white/10 shadow-[-30px_0_80px_-40px_rgba(0,0,0,0.9)]',
            'transition-transform duration-300 ease-out',
            open ? 'translate-x-0' : 'translate-x-full',
          )}
        >
          <header className="flex items-center justify-between gap-3 border-b border-white/8 px-4 py-3.5">
            <div className="flex items-center gap-2.5">
              <span className="grid size-8 place-items-center rounded-full border border-orb/30 bg-orb/[0.08]">
                <MessageSquare className="size-4 text-orb" aria-hidden="true" />
              </span>
              <div>
                <h2 className="text-[0.88rem] font-semibold text-ink">
                  {t('chat_title')}
                </h2>
                <p className="font-mono text-[0.58rem] tracking-[0.1em] text-ink-3 uppercase">
                  {mode === 'llm'
                    ? t('chat_mode_llm')
                    : mode === 'fallback'
                      ? t('chat_mode_fallback')
                      : '…'}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label={t('chat_close')}
              className="rounded-md p-1.5 text-ink-3 transition-colors hover:bg-white/[0.06] hover:text-ink"
            >
              <X className="size-4" aria-hidden="true" />
            </button>
          </header>

          <div
            ref={listRef}
            className="flex-1 overflow-y-auto px-4 py-4"
            aria-live="polite"
          >
            <ul className="flex flex-col gap-3">
              {messages.slice(-MAX_VISIBLE).map((message, index) => {
                const mine = message.role === 'user'
                return (
                  <li
                    key={`${index}-${message.role}`}
                    className={cx('flex', mine ? 'justify-end' : 'justify-start')}
                  >
                    <div
                      className={cx(
                        'max-w-[85%] rounded-[12px] px-3 py-2 text-[0.82rem] leading-relaxed whitespace-pre-line',
                        mine
                          ? 'border border-orb/25 bg-orb/[0.10] text-ink'
                          : 'border border-white/8 bg-white/[0.03] text-ink-2',
                      )}
                    >
                      {message.content}
                    </div>
                  </li>
                )
              })}
            </ul>

            {pending ? (
              <div className="mt-3">
                <Spinner label={t('loading')} />
              </div>
            ) : null}

            {error ? (
              <div className="mt-3 flex items-center justify-between gap-2 rounded-[10px] border border-bad/30 bg-bad/8 px-3 py-2">
                <p className="text-[0.76rem] leading-snug text-bad">{error}</p>
                <Button
                  size="sm"
                  variant="ghost"
                  icon={<RefreshCw className="size-3.5" aria-hidden="true" />}
                  onClick={() => void send()}
                >
                  {t('retry')}
                </Button>
              </div>
            ) : null}
          </div>

          <form
            onSubmit={(event) => {
              event.preventDefault()
              void send()
            }}
            className="flex items-end gap-2 border-t border-white/8 px-3 py-3"
          >
            <label htmlFor="chat-input" className="sr-only">
              {t('chat_placeholder')}
            </label>
            <input
              id="chat-input"
              ref={inputRef}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder={t('chat_placeholder')}
              disabled={pending}
              maxLength={2000}
              className="h-10 min-h-10 flex-1 rounded-[10px] border border-white/10 bg-white/[0.03] px-3 text-[0.84rem] text-ink placeholder:text-ink-3/70 hover:border-white/16 focus:border-orb/50 focus:outline-none"
            />
            <Button
              type="submit"
              variant="primary"
              size="sm"
              disabled={!draft.trim() || pending}
              icon={<Send className="size-3.5" aria-hidden="true" />}
              className="h-10 min-h-10"
            >
              {t('chat_send')}
            </Button>
          </form>

          <div className="flex items-center justify-between border-t border-white/8 px-4 py-2">
            <Pill tone="idle">{messages.length} msg</Pill>
            <a
              href="https://rospin.org"
              target="_blank"
              rel="noreferrer noopener"
              className="inline-flex items-center gap-1 font-mono text-[0.58rem] tracking-[0.1em] text-ink-3 uppercase transition-colors hover:text-orb"
            >
              rospin.org
              <ArrowUpRight className="size-3" aria-hidden="true" />
            </a>
          </div>
        </aside>
      </div>
    </>
  )
}
