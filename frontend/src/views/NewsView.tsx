/**
 * ROSPIN newsroom — the organisation announcement feed.
 *
 * Parity with `platform_roles.render_news_panel` in the Streamlit client:
 * editors draft articles and move them through the DRAFT → REVIEW →
 * PUBLISHED workflow; everyone else reads the published feed.
 */

import { useState } from 'react'

import { CalendarDays, Newspaper, PenLine, RefreshCw, Send } from 'lucide-react'

import {
  Button,
  Card,
  EmptyState,
  ErrorNote,
  Panel,
  Pill,
  Select,
  Spinner,
  TextArea,
  TextInput,
} from '../components/ui'
import { platform } from '../lib/api'
import { formatDate } from '../lib/labels'
import { NEWS_STATUSES } from '../lib/types'
import type { NewsPublic, NewsStatus } from '../lib/types'
import { useAction, useResource } from '../lib/useResource'
import { useLang, useT } from '../state/lang'
import { useSession } from '../state/session'
import { useToast } from '../state/toast'

/** Editorial status → pill tone: published is live, review is pending. */
function newsTone(status: NewsStatus): 'ok' | 'warn' | 'idle' {
  if (status === 'PUBLISHED') return 'ok'
  if (status === 'REVIEW') return 'warn'
  return 'idle'
}

function isNewsStatus(value: string): value is NewsStatus {
  return (NEWS_STATUSES as readonly string[]).includes(value)
}

export function NewsView() {
  const { token, hasRole } = useSession()
  const t = useT()
  const toast = useToast()
  const canEdit = hasRole('EDITOR_STIRI', 'ADMIN')

  const articles = useResource(
    async () => (token ? platform.news(token) : []),
    `news.list:${token ?? 'anonymous'}`,
  )

  const [title, setTitle] = useState('')
  const [body, setBody] = useState('')
  const save = useAction()

  async function handleSave() {
    if (!token) return
    const saved = await save.run(() =>
      platform.createNews(token, { title: title.trim(), body: body.trim() }),
    )
    if (!saved) return
    toast.success(t('news_saved'))
    setTitle('')
    setBody('')
    articles.reload()
  }

  const feed = (
    <div className="flex flex-col gap-3">
      {articles.loading && !articles.data ? <Spinner label={t('loading')} /> : null}

      {articles.error ? (
        <div className="flex flex-wrap items-center gap-3">
          <ErrorNote message={articles.error} />
          <Button
            size="sm"
            onClick={articles.reload}
            icon={<RefreshCw className="size-3.5" aria-hidden="true" />}
          >
            {t('retry')}
          </Button>
        </div>
      ) : null}

      {!articles.loading &&
      !articles.error &&
      articles.data &&
      articles.data.length === 0 ? (
        <EmptyState
          title={t('news_empty')}
          icon={<Newspaper className="size-6" aria-hidden="true" />}
        />
      ) : null}

      {articles.data && articles.data.length > 0 ? (
        <div className="flex flex-col gap-4">
          {articles.data.map((article) => (
            <NewsCard
              key={article.id}
              article={article}
              token={token}
              canEdit={canEdit}
              onChanged={articles.reload}
            />
          ))}
        </div>
      ) : null}
    </div>
  )

  const compose = canEdit ? (
    <aside className="xl:sticky xl:top-5 xl:order-2">
      <Panel
        id="news-compose"
        title={
          <span className="inline-flex items-center gap-2">
            <PenLine className="size-4 text-ink-3" aria-hidden="true" />
            {t('news_new')}
          </span>
        }
      >
        <form
          onSubmit={(event) => {
            event.preventDefault()
            void handleSave()
          }}
          className="flex flex-col gap-3.5"
        >
          <TextInput
            label={t('news_title_field')}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            required
            minLength={3}
            maxLength={200}
            autoComplete="off"
          />
          <TextArea
            label={t('news_body_field')}
            value={body}
            onChange={(event) => setBody(event.target.value)}
            required
            minLength={5}
            maxLength={5000}
            rows={8}
          />
          <Button
            type="submit"
            variant="primary"
            block
            loading={save.pending}
            icon={<Send className="size-4" aria-hidden="true" />}
          >
            {t('news_save_draft')}
          </Button>
          {save.error ? <ErrorNote message={save.error} /> : null}
        </form>
      </Panel>
    </aside>
  ) : null

  return (
    <div className="flex flex-col gap-6">
      <header>
        <p className="telemetry mb-1.5">{t('nav_news')}</p>
        <h1 className="text-[1.5rem] leading-tight font-semibold tracking-[-0.02em] text-ink sm:text-[1.7rem]">
          {t('news_title')}
        </h1>
        <p className="mt-1.5 max-w-[72ch] text-[0.85rem] leading-relaxed text-ink-2">
          {t('news_caption')}
        </p>
      </header>

      <div
        className={
          canEdit
            ? 'grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_22rem]'
            : 'grid gap-5'
        }
      >
        {compose}
        <div className="min-w-0 xl:order-1">{feed}</div>
      </div>
    </div>
  )
}

function NewsCard({
  article,
  token,
  canEdit,
  onChanged,
}: {
  article: NewsPublic
  token: string | null
  canEdit: boolean
  onChanged: () => void
}) {
  const { lang } = useLang()
  const t = useT()
  const toast = useToast()
  const update = useAction()
  const [status, setStatus] = useState<NewsStatus>(article.status)

  const statusOptions = NEWS_STATUSES.map((value) => ({
    value,
    label: value,
  }))

  async function handleUpdate() {
    if (!token) return
    const updated = await update.run(() =>
      platform.setNewsStatus(token, article.id, status),
    )
    if (!updated) return
    toast.success(t('status_ok', { status }))
    onChanged()
  }

  return (
    <Card as="article" className="rounded-[14px] p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <Pill tone={newsTone(article.status)} dot={article.status === 'PUBLISHED'}>
            {article.status}
          </Pill>
          <span className="flex items-center gap-1.5 text-ink-3">
            <CalendarDays className="size-3.5" aria-hidden="true" />
            <span className="font-mono text-[0.7rem] tabular-nums">
              {formatDate(article.publishedAt ?? article.createdAt, lang)}
            </span>
          </span>
        </div>
        <p className="text-[0.72rem] text-ink-3">
          <span className="telemetry mr-2">{t('news_author')}</span>
          <span className="text-ink-2">{article.authorName ?? '—'}</span>
        </p>
      </div>

      <h2 className="mt-3 text-[1.15rem] font-semibold leading-snug tracking-[-0.01em] text-balance text-ink sm:text-[1.25rem]">
        {article.title}
      </h2>

      <p className="mt-2 max-w-[80ch] whitespace-pre-line text-[0.85rem] leading-relaxed text-ink-2">
        {article.body}
      </p>

      {canEdit ? (
        <form
          onSubmit={(event) => {
            event.preventDefault()
            void handleUpdate()
          }}
          className="mt-4 flex flex-wrap items-end gap-2 border-t border-white/8 pt-3"
        >
          <div className="w-[12rem]">
            <Select
              label={t('news_status')}
              options={statusOptions}
              value={status}
              onChange={(event) => {
                const next = event.target.value
                if (isNewsStatus(next)) setStatus(next)
              }}
            />
          </div>
          <Button
            type="submit"
            size="sm"
            loading={update.pending}
            icon={<RefreshCw className="size-3.5" aria-hidden="true" />}
          >
            {t('news_update')}
          </Button>
        </form>
      ) : null}

      {update.error ? (
        <div className="mt-2">
          <ErrorNote message={update.error} />
        </div>
      ) : null}
    </Card>
  )
}
