/**
 * ROSPIN Academy — module catalogue, course-role assignment and Space Quiz.
 *
 * Parity with `platform_roles.render_courses_games_panel` in the Streamlit
 * client: the points readout, editor-only module authoring and per-course
 * role assignment, idempotent lesson completion (+20 pts) and the +10 pts quiz.
 */

import { useState } from 'react'

import {
  BadgeCheck,
  CalendarDays,
  GraduationCap,
  Plus,
  RefreshCw,
  Sparkles,
  Star,
  Telescope,
  UserRound,
} from 'lucide-react'

import {
  Button,
  Card,
  EmptyState,
  ErrorNote,
  Panel,
  Pill,
  Select,
  Spinner,
  Stat,
  TextArea,
  TextInput,
  cx,
} from '../components/ui'
import { platform } from '../lib/api'
import { branchLabel, formatDate, formatNumber } from '../lib/labels'
import { sceneChannels } from '../lib/scene-director'
import { BRANCHES } from '../lib/types'
import type { Branch, CoursePublic, SpaceQuiz } from '../lib/types'
import { useAction, useResource } from '../lib/useResource'
import { useLang, useT } from '../state/lang'
import { useSession } from '../state/session'
import { useToast } from '../state/toast'

const COURSE_ROLES = ['STUDENT', 'INSTRUCTOR'] as const
type CourseRole = (typeof COURSE_ROLES)[number]

interface Note {
  tone: 'ok' | 'bad'
  text: string
}

function isBranch(value: string): value is Branch {
  return (BRANCHES as readonly string[]).includes(value)
}

/** Persistent live region: announces the outcome of a card action. */
function ResultLine({ note }: { note: Note | null }) {
  return (
    <div role="status" aria-live="polite">
      {note ? (
        <p
          className={cx(
            'mt-2 text-[0.74rem] leading-snug',
            note.tone === 'bad' ? 'text-bad' : 'text-ok',
          )}
        >
          {note.text}
        </p>
      ) : null}
    </div>
  )
}

export function CoursesView() {
  const { token, hasRole } = useSession()
  const { lang } = useLang()
  const t = useT()
  const toast = useToast()
  const canEdit = hasRole('EDITOR_CURS', 'ADMIN')

  const balance = useResource(
    async () => (token ? platform.pointsBalance(token) : null),
    `courses.balance:${token ?? 'anonymous'}`,
  )
  const courses = useResource(
    async () => (token ? platform.courses(token) : []),
    `courses.list:${token ?? 'anonymous'}`,
  )
  const quizzes = useResource(
    async () => (token ? platform.quizzes(token) : []),
    `courses.quiz:${token ?? 'anonymous'}`,
  )

  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [branch, setBranch] = useState('')
  const create = useAction()

  const branchOptions = [
    { value: '', label: t('branch_all') },
    ...BRANCHES.map((value) => ({ value, label: branchLabel(value) })),
  ]

  const balanceValue = balance.data
    ? formatNumber(balance.data.balance, lang)
    : '—'

  async function handleCreate() {
    if (!token) return
    const created = await create.run(() =>
      platform.createCourse(token, {
        title: title.trim(),
        description: description.trim(),
        branch: isBranch(branch) ? branch : null,
      }),
    )
    if (!created) return
    toast.success(`${t('crs_available')} · ${created.title}`)
    setTitle('')
    setDescription('')
    setBranch('')
    courses.reload()
  }

  function handleCourseChanged() {
    courses.reload()
    balance.reload()
  }

  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <p className="telemetry mb-1.5">{t('nav_courses')}</p>
          <h1 className="text-[1.5rem] leading-tight font-semibold tracking-[-0.02em] text-ink sm:text-[1.7rem]">
            {t('crs_title')}
          </h1>
          <p className="mt-1.5 max-w-[72ch] text-[0.85rem] leading-relaxed text-ink-2">
            {t('crs_caption')}
          </p>
        </div>
        <div className="w-[min(100%,14rem)] shrink-0">
          <Stat
            label={t('crs_points')}
            value={balanceValue}
            unit="pts"
            tone="solar"
          />
        </div>
      </header>

      {balance.error ? <ErrorNote message={balance.error} /> : null}

      {canEdit ? (
        <Panel id="courses-create" title={t('crs_create')}>
          <form
            onSubmit={(event) => {
              event.preventDefault()
              void handleCreate()
            }}
            className="flex flex-col gap-3.5"
          >
            <div className="grid gap-3.5 sm:grid-cols-2">
              <TextInput
                label={t('crs_title_field')}
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                required
                minLength={3}
                maxLength={150}
                autoComplete="off"
              />
              <Select
                label={t('branch')}
                options={branchOptions}
                value={branch}
                onChange={(event) => setBranch(event.target.value)}
              />
            </div>
            <TextArea
              label={t('crs_desc_field')}
              hint={t('optional')}
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              rows={3}
              maxLength={1000}
            />
            <div>
              <Button
                type="submit"
                variant="primary"
                loading={create.pending}
                icon={<Plus className="size-4" aria-hidden="true" />}
              >
                {t('crs_create_btn')}
              </Button>
            </div>
            {create.error ? <ErrorNote message={create.error} /> : null}
          </form>
        </Panel>
      ) : null}

      <section aria-labelledby="courses-modules" className="flex flex-col gap-3">
        <h2
          id="courses-modules"
          className="text-[1.02rem] font-semibold tracking-[-0.01em] text-ink"
        >
          {t('crs_available')}
        </h2>

        {courses.loading && !courses.data ? <Spinner label={t('loading')} /> : null}

        {courses.error ? (
          <div className="flex flex-wrap items-center gap-3">
            <ErrorNote message={courses.error} />
            <Button
              size="sm"
              onClick={courses.reload}
              icon={<RefreshCw className="size-3.5" aria-hidden="true" />}
            >
              {t('retry')}
            </Button>
          </div>
        ) : null}

        {!courses.loading &&
        !courses.error &&
        courses.data &&
        courses.data.length === 0 ? (
          <EmptyState
            title={t('crs_empty')}
            icon={<GraduationCap className="size-6" aria-hidden="true" />}
          />
        ) : null}

        {courses.data && courses.data.length > 0 ? (
          <ul className="grid gap-4 lg:grid-cols-2">
            {courses.data.map((course) => (
              <CourseCard
                key={course.id}
                course={course}
                token={token}
                canEdit={canEdit}
                onChanged={handleCourseChanged}
              />
            ))}
          </ul>
        ) : null}
      </section>

      <section aria-labelledby="courses-quiz" className="flex flex-col gap-3">
        <header className="flex items-center gap-2.5">
          <span className="grid size-8 shrink-0 place-items-center rounded-[9px] border border-solar/25 bg-solar/10 text-solar">
            <Telescope className="size-4" aria-hidden="true" />
          </span>
          <h2
            id="courses-quiz"
            className="text-[1.02rem] font-semibold tracking-[-0.01em] text-ink"
          >
            {t('crs_quiz_header')}
          </h2>
        </header>

        {quizzes.loading && !quizzes.data ? <Spinner label={t('loading')} /> : null}

        {quizzes.error ? (
          <div className="flex flex-wrap items-center gap-3">
            <ErrorNote message={quizzes.error} />
            <Button
              size="sm"
              onClick={quizzes.reload}
              icon={<RefreshCw className="size-3.5" aria-hidden="true" />}
            >
              {t('retry')}
            </Button>
          </div>
        ) : null}

        {quizzes.data && quizzes.data.length > 0 ? (
          <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {quizzes.data.map((quiz) => (
              <QuizCard
                key={quiz.quizId}
                quiz={quiz}
                token={token}
                onPointsChanged={() => balance.reload()}
              />
            ))}
          </ul>
        ) : null}
      </section>
    </div>
  )
}

function CourseCard({
  course,
  token,
  canEdit,
  onChanged,
}: {
  course: CoursePublic
  token: string | null
  canEdit: boolean
  onChanged: () => void
}) {
  const { lang } = useLang()
  const t = useT()
  const complete = useAction()
  const assign = useAction()
  const [note, setNote] = useState<Note | null>(null)
  const [userId, setUserId] = useState('')
  const [courseRole, setCourseRole] = useState<CourseRole>('STUDENT')

  const roleOptions = COURSE_ROLES.map((role) => ({
    value: role,
    label: role,
  }))

  async function handleComplete() {
    if (!token) return
    setNote(null)
    const result = await complete.run(() =>
      platform.completeCourse(token, course.id),
    )
    if (!result) return
    const awarded = Boolean(result.created || result.pointsAwarded)
    setNote({
      tone: 'ok',
      text: awarded ? t('crs_completed') : t('crs_already'),
    })
    onChanged()
    sceneChannels.firePulse('generate')
  }

  async function handleAssign() {
    if (!token) return
    const parsed = Number.parseInt(userId, 10)
    // The number input carries `required`/`min`, so this only guards
    // programmatic submits.
    if (!Number.isInteger(parsed) || parsed < 1) return
    setNote(null)
    const assigned = await assign.run(() =>
      platform.assignCourseRole(token, course.id, parsed, courseRole),
    )
    if (assigned === null || assigned === undefined) return
    setNote({
      tone: 'ok',
      text: t('admin_role_assigned', { role: courseRole }),
    })
    onChanged()
  }

  return (
    <Card as="li" className="flex flex-col rounded-[14px] p-4 sm:p-5">
      <div className="flex items-start gap-3">
        <span className="mt-0.5 grid size-9 shrink-0 place-items-center rounded-[10px] border border-white/10 bg-white/[0.03] text-orb">
          <GraduationCap className="size-[1.05rem]" aria-hidden="true" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <h3 className="min-w-0 text-[0.98rem] font-semibold leading-snug text-ink">
              {course.title}
            </h3>
            <Pill>{course.branch ? branchLabel(course.branch) : t('branch_all')}</Pill>
          </div>
          {course.description ? (
            <p className="mt-1.5 text-[0.8rem] leading-relaxed text-ink-2">
              {course.description}
            </p>
          ) : null}
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-white/8 pt-3">
        <span className="flex items-center gap-1.5 text-ink-3">
          <CalendarDays className="size-3.5" aria-hidden="true" />
          <span className="font-mono text-[0.7rem] tabular-nums">
            {formatDate(course.createdAt, lang)}
          </span>
        </span>
        <Button
          size="sm"
          loading={complete.pending}
          onClick={() => void handleComplete()}
          icon={<Sparkles className="size-3.5" aria-hidden="true" />}
        >
          {t('crs_complete')}
        </Button>
      </div>

      <ResultLine note={note} />
      {complete.error ? (
        <div className="mt-2">
          <ErrorNote message={complete.error} />
        </div>
      ) : null}

      {canEdit ? (
        <form
          onSubmit={(event) => {
            event.preventDefault()
            void handleAssign()
          }}
          className="mt-3 border-t border-white/8 pt-3"
        >
          <div className="flex flex-wrap items-end gap-2">
            <div className="w-[6.5rem]">
              <TextInput
                label={t('crs_user_id')}
                type="number"
                min={1}
                step={1}
                required
                value={userId}
                onChange={(event) => setUserId(event.target.value)}
              />
            </div>
            <div className="w-[8.5rem]">
              <Select
                label={t('crs_role')}
                options={roleOptions}
                value={courseRole}
                onChange={(event) => {
                  const next = event.target.value
                  if (next === 'STUDENT' || next === 'INSTRUCTOR') {
                    setCourseRole(next)
                  }
                }}
              />
            </div>
            <Button
              type="submit"
              size="sm"
              loading={assign.pending}
              icon={<UserRound className="size-3.5" aria-hidden="true" />}
            >
              {t('crs_assign_role')}
            </Button>
          </div>
          {assign.error ? (
            <div className="mt-2">
              <ErrorNote message={assign.error} />
            </div>
          ) : null}
        </form>
      ) : null}
    </Card>
  )
}

function QuizCard({
  quiz,
  token,
  onPointsChanged,
}: {
  quiz: SpaceQuiz
  token: string | null
  onPointsChanged: () => void
}) {
  const t = useT()
  const check = useAction()
  const [answer, setAnswer] = useState('')
  const [note, setNote] = useState<Note | null>(null)

  async function handleCheck() {
    if (!token) return
    const trimmed = answer.trim()
    if (!trimmed) return
    setNote(null)
    const result = await check.run(() =>
      platform.answerQuiz(token, quiz.quizId, trimmed),
    )
    if (!result) return
    if (result.correct) {
      setNote({
        tone: 'ok',
        text: result.pointsAwarded
          ? t('crs_quiz_correct')
          : t('crs_quiz_correct_no_points'),
      })
      onPointsChanged()
    } else {
      setNote({
        tone: 'bad',
        text:
          result.message && result.message.trim()
            ? result.message
            : t('crs_quiz_wrong'),
      })
    }
  }

  return (
    <Card as="li" className="flex flex-col rounded-[14px] p-4 sm:p-5">
      <div className="flex items-start justify-between gap-2">
        <span className="grid size-8 shrink-0 place-items-center rounded-[9px] border border-solar/25 bg-solar/10 text-solar">
          <Star className="size-4" aria-hidden="true" />
        </span>
        <Pill tone="solar">
          {t('crs_quiz_points', { points: quiz.points })}
        </Pill>
      </div>

      <p className="mt-3 text-[0.9rem] font-medium leading-snug text-ink">
        {quiz.question}
      </p>

      <form
        onSubmit={(event) => {
          event.preventDefault()
          void handleCheck()
        }}
        className="mt-3 flex flex-col gap-2.5"
      >
        <TextInput
          label={t('crs_quiz_answer')}
          value={answer}
          onChange={(event) => setAnswer(event.target.value)}
          required
          maxLength={120}
          autoComplete="off"
        />
        <div>
          <Button
            type="submit"
            size="sm"
            loading={check.pending}
            icon={<BadgeCheck className="size-3.5" aria-hidden="true" />}
          >
            {t('crs_quiz_check')}
          </Button>
        </div>
      </form>

      <ResultLine note={note} />
      {check.error ? (
        <div className="mt-2">
          <ErrorNote message={check.error} />
        </div>
      ) : null}
    </Card>
  )
}
