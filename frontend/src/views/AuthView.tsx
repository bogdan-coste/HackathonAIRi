/**
 * The auth landing.
 *
 * One full-viewport hero with the live rocket and tricolor ribbon behind it, then
 * three ROSPIN pillars. GSAP runs the hero entrance once and scrubs the scene
 * camera across the story; nothing fades in on every section.
 */

import { useEffect, useRef, useState } from 'react'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import { ArrowRight, CircleCheckBig, Satellite } from 'lucide-react'

import { AuthCard } from './AuthCard'
import { BrandMark, Wordmark } from '../components/Brand'
import { LangToggle } from '../components/LangToggle'
import { Modal } from '../components/ui'
import { SignupForm } from '../components/SignupForm'
import { useLang } from '../state/lang'
import type { MessageKey } from '../lib/i18n'
import { BRANCHES } from '../lib/types'
import { BRANCH_LABEL } from '../lib/labels'
import { prefersReducedMotion, sceneChannels } from '../lib/scene-director'
import { useSmoothScroll } from '../lib/useSmoothScroll'
import { useFlightScroll } from '../three/useFlightScroll'

gsap.registerPlugin(ScrollTrigger)

/** The hero headline, split so each line can reveal on its own. */
const HERO_LINES: readonly MessageKey[] = [
  'auth_hero_line_1',
  'auth_hero_line_2',
  'auth_hero_line_3',
]

const SPECS = [
  { label: 'fact_altitude', value: '465', unit: 'km' },
  { label: 'fact_resolution', value: '36', unit: 'm/px' },
  { label: 'fact_payload', value: 'FPGA', unit: '3P' },
  { label: 'fact_lifetime', value: '2', unitKey: 'unit_years' },
] as const

export function AuthView() {
  const { t } = useLang()
  const root = useRef<HTMLDivElement>(null)
  const [signupOpen, setSignupOpen] = useState(false)

  useSmoothScroll(!signupOpen)
  useFlightScroll()

  useEffect(() => {
    if (!root.current) return
    const reduced = prefersReducedMotion()

    const ctx = gsap.context(() => {
      // Hero entrance — runs once, on load.
      if (!reduced) {
        // The headline reveals line by line out of its own clipping box.
        gsap.from('[data-line]', {
          yPercent: 118,
          duration: 1.1,
          ease: 'power4.out',
          stagger: 0.085,
          delay: 0.05,
        })

        gsap.from('[data-enter]', {
          y: 20,
          opacity: 0,
          duration: 0.85,
          stagger: 0.075,
          delay: 0.18,
          ease: 'power3.out',
          clearProps: 'transform,opacity',
        })
      }

      // Scrub the 3D camera across the story. This is the only scroll-linked
      // motion on the page: nothing in the DOM moves because the page scrolled.
      const story = root.current?.querySelector<HTMLElement>('[data-story]')
      if (story) {
        ScrollTrigger.create({
          trigger: story,
          start: 'top 85%',
          end: 'bottom bottom',
          onUpdate: (self) => {
            sceneChannels.authProgress = self.progress
          },
        })
      } else {
        sceneChannels.authProgress = 0
      }

      // The one dealt moment: each pillar draws its hairline rule on entry.
      if (!reduced) {
        for (const rule of gsap.utils.toArray<HTMLElement>('[data-rule]')) {
          gsap.fromTo(
            rule,
            { scaleX: 0 },
            {
              scaleX: 1,
              duration: 1.1,
              ease: 'power2.out',
              scrollTrigger: { trigger: rule, start: 'top 90%', once: true },
            },
          )
        }
      }
    }, root)

    return () => {
      ctx.revert()
      sceneChannels.authProgress = 0
    }
  }, [])

  return (
    <div ref={root} className="relative">
      {/* ---------------------------------------------------------- *
       * Hero
       * ---------------------------------------------------------- */}
      <section className="relative flex min-h-[100svh] flex-col">
        {/* Anchors the headline against the ribbon behind it. */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 z-0"
          style={{
            background:
              'radial-gradient(60% 72% at 30% 55%, rgba(11,11,14,0.6) 0%, rgba(11,11,14,0.4) 45%, rgba(11,11,14,0.12) 72%, rgba(11,11,14,0) 92%)',
          }}
        />
        {/* Left column: keeps the eyebrow, lede and telemetry readable where the
            ribbon crosses them, without flattening the artwork. */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-y-0 left-0 z-0 hidden w-[56%] lg:block"
          style={{
            background:
              'linear-gradient(90deg, rgba(11,11,14,0.68) 0%, rgba(11,11,14,0.44) 30%, rgba(11,11,14,0.12) 58%, rgba(11,11,14,0) 80%)',
          }}
        />
        {/* Top bar: the ribbon crosses it on its way out of frame. */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-0 top-0 z-0 h-24"
          style={{
            background:
              'linear-gradient(180deg, rgba(11,11,14,0.92) 0%, rgba(11,11,14,0.56) 46%, rgba(11,11,14,0) 100%)',
          }}
        />
        {/* Pool behind the left metrics so ALTITUDINE / REZOLUȚIE stay crisp
            while the ribbon expands underneath them. */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute bottom-0 left-0 z-0 h-[46%] w-[64%] max-w-[54rem]"
          style={{
            background:
              'radial-gradient(66% 72% at 30% 60%, rgba(11,11,14,0.76) 0%, rgba(11,11,14,0.5) 46%, rgba(11,11,14,0) 86%)',
          }}
        />
        <div className="relative z-10 mx-auto flex w-full max-w-[1440px] flex-1 flex-col px-5 sm:px-8 lg:px-12">
          <header className="flex items-center justify-between gap-4 py-5">
            <div data-enter>
              <Wordmark />
            </div>
            <div className="flex items-center gap-3">
              <span className="telemetry hidden md:inline">
                ROSPIN-SAT-1 · SSO 465 km
              </span>
              <LangToggle />
            </div>
          </header>

          <div className="grid flex-1 items-center gap-10 pb-14 pt-4 lg:grid-cols-[minmax(0,1fr)_minmax(20rem,24rem)] lg:justify-between lg:gap-16 lg:pb-20">
            <div className="min-w-0">
              <p data-enter className="telemetry text-orb/80">
                Romanian Space Initiative
              </p>

              <h1
                aria-label={t('auth_hero_h1')}
                className="hero-type mt-4 text-[clamp(2.15rem,5vw,4rem)] leading-[0.98] font-semibold tracking-[-0.035em] text-ink"
              >
                {HERO_LINES.map((line) => (
                  <span
                    key={line}
                    aria-hidden="true"
                    className="block -mb-[0.14em] overflow-hidden pb-[0.14em]"
                  >
                    <span data-line className="block will-change-transform">
                      {t(line)}
                    </span>
                  </span>
                ))}
              </h1>

              <p
                data-enter
                className="hero-type mt-5 max-w-[54ch] text-[0.95rem] leading-relaxed text-ink-2"
              >
                {t('auth_hero_lede')}
              </p>

              <dl
                data-enter
                className="hero-type mt-8 grid max-w-[36rem] grid-cols-2 gap-x-6 gap-y-4 border-t border-white/8 pt-5 sm:grid-cols-4"
              >
                {SPECS.map((spec) => (
                  <div key={spec.label} className="min-w-0">
                    <dt className="telemetry">{t(spec.label)}</dt>
                    <dd className="mt-1.5 flex items-baseline gap-1">
                      <span className="font-mono text-[1.05rem] tabular-nums text-ink">
                        {spec.value}
                      </span>
                      <span className="font-mono text-[0.62rem] tracking-[0.1em] text-ink-3">
                        {'unitKey' in spec ? t(spec.unitKey) : spec.unit}
                      </span>
                    </dd>
                  </div>
                ))}
              </dl>

              <p
                data-enter
                className="mt-8 flex items-center gap-2.5 text-ink-3"
              >
                <span className="drift-down inline-flex">
                  <ArrowRight className="size-3.5 rotate-90" aria-hidden="true" />
                </span>
                <span className="telemetry">{t('auth_hero_scroll')}</span>
              </p>
            </div>

            <div data-enter className="min-w-0">
              <AuthCard onCreateAccount={() => setSignupOpen(true)} />
            </div>
          </div>
        </div>
      </section>

      {/* ---------------------------------------------------------- *
       * Story
       * ---------------------------------------------------------- */}
      <div data-story className="story-type">
        {/* Technology */}
        <section className="relative border-t border-white/8">
          <SectionScrim x="25%" />
          <div className="relative z-10 mx-auto w-full max-w-[1440px] px-5 py-20 sm:px-8 lg:px-12 lg:py-28">
            <div className="grid gap-12 lg:grid-cols-[0.92fr_1.08fr] lg:gap-16">
              <div className="min-w-0">
                <span
                  data-rule
                  className="block h-px w-full origin-left bg-gradient-to-r from-orb/55 via-orb/20 to-transparent"
                />
                <p className="telemetry mt-5 text-orb/75">
                  {t('auth_story_tech_eyebrow')}
                </p>
                <h2 className="mt-3 max-w-[24ch] text-[clamp(1.55rem,2.9vw,2.45rem)] leading-[1.06] font-semibold tracking-[-0.025em] text-ink">
                  {t('auth_story_tech_title')}
                </h2>
                <p className="mt-4 max-w-[48ch] text-[0.92rem] leading-relaxed text-ink-2">
                  {t('auth_story_tech_body')}
                </p>
                <p className="mt-6 inline-flex items-center gap-2 rounded-full border border-orb/25 bg-orb/[0.06] px-3 py-1.5 font-mono text-[0.64rem] tracking-[0.12em] text-orb uppercase">
                  <Satellite className="size-3.5" aria-hidden="true" />
                  {t('scene_scanning')}
                </p>
              </div>

              <div className="grid content-start gap-3 sm:grid-cols-2">
                <SpecPlate
                  label={t('fact_altitude')}
                  value="465"
                  unit="km"
                  note={t('spec_note_sso')}
                />
                <SpecPlate
                  label={t('fact_resolution')}
                  value="36"
                  unit="m/px"
                  note={t('spec_note_rgb')}
                />
                <SpecPlate
                  label={t('fact_payload')}
                  value="FPGA"
                  unit="3P"
                  note={t('spec_note_3p')}
                />
                <SpecPlate
                  label={t('fact_lifetime')}
                  value="2"
                  unit={t('unit_years')}
                  note={t('spec_note_launch')}
                />
              </div>
            </div>
          </div>
        </section>

        {/* Education */}
        <section className="relative border-t border-white/8">
          <SectionScrim x="76%" />
          <div className="relative z-10 mx-auto w-full max-w-[1440px] px-5 py-20 sm:px-8 lg:px-12 lg:py-28">
            <div className="grid gap-12 lg:grid-cols-[1.08fr_0.92fr] lg:gap-16">
              <div className="order-2 grid content-start gap-3 lg:order-1">
                <ol className="grid gap-3">
                  {(
                    [
                      ['01', 'edu_level_1'],
                      ['02', 'edu_level_2'],
                      ['03', 'edu_level_3'],
                    ] as const
                  ).map(([index, key]) => (
                    <li
                      key={index}
                      className="glass flex items-center gap-4 rounded-[14px] px-4 py-3.5"
                    >
                      <span className="font-mono text-[0.68rem] tracking-[0.14em] text-orb/70">
                        {index}
                      </span>
                      <span className="h-6 w-px bg-white/10" aria-hidden="true" />
                      <span className="text-[0.88rem] leading-snug text-ink">
                        {t(key)}
                      </span>
                    </li>
                  ))}
                </ol>
                <div className="glass grid grid-cols-3 gap-3 rounded-[14px] px-4 py-4">
                  <MiniStat value="19" label={t('auth_stat_speakers')} />
                  <MiniStat value="10" label={t('auth_stat_weeks')} />
                  <MiniStat value="3" label={t('auth_stat_levels')} />
                </div>
              </div>

              <div className="order-1 min-w-0 lg:order-2">
                <span
                  data-rule
                  className="block h-px w-full origin-left bg-gradient-to-r from-solar/55 via-solar/20 to-transparent"
                />
                <p className="telemetry mt-5 text-solar/80">
                  {t('auth_story_edu_eyebrow')}
                </p>
                <h2 className="mt-3 max-w-[24ch] text-[clamp(1.55rem,2.9vw,2.45rem)] leading-[1.06] font-semibold tracking-[-0.025em] text-ink">
                  {t('auth_story_edu_title')}
                </h2>
                <p className="mt-4 max-w-[48ch] text-[0.92rem] leading-relaxed text-ink-2">
                  {t('auth_story_edu_body')}
                </p>
              </div>
            </div>
          </div>
        </section>

        {/* Community */}
        <section className="relative border-t border-white/8">
          <SectionScrim x="25%" />
          <div className="relative z-10 mx-auto w-full max-w-[1440px] px-5 py-20 sm:px-8 lg:px-12 lg:py-28">
            <div className="grid gap-12 lg:grid-cols-[0.92fr_1.08fr] lg:gap-16">
              <div className="min-w-0">
                <span
                  data-rule
                  className="block h-px w-full origin-left bg-gradient-to-r from-orb/55 via-orb/20 to-transparent"
                />
                <p className="telemetry mt-5 text-orb/75">
                  {t('auth_story_community_eyebrow')}
                </p>
                <h2 className="mt-3 max-w-[24ch] text-[clamp(1.55rem,2.9vw,2.45rem)] leading-[1.06] font-semibold tracking-[-0.025em] text-ink">
                  {t('auth_story_community_title')}
                </h2>
                <p className="mt-4 max-w-[48ch] text-[0.92rem] leading-relaxed text-ink-2">
                  {t('auth_story_community_body')}
                </p>
              </div>

              <ul className="grid content-start gap-2.5">
                {BRANCHES.map((branch, index) => (
                  <li
                    key={branch}
                    className="glass group flex items-center justify-between gap-4 rounded-[12px] px-4 py-3 transition-colors duration-200 hover:border-orb/25 hover:bg-white/[0.05]"
                  >
                    <span className="flex items-center gap-3">
                      <span className="font-mono text-[0.64rem] tracking-[0.12em] text-ink-3">
                        {String(index + 1).padStart(2, '0')}
                      </span>
                      <span className="text-[0.9rem] text-ink">
                        {BRANCH_LABEL[branch]}
                      </span>
                    </span>
                    <CircleCheckBig
                      className="size-3.5 text-orb/45 transition-colors group-hover:text-orb"
                      aria-hidden="true"
                    />
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </section>
      </div>

      {/* ---------------------------------------------------------- *
       * Footer
       * ---------------------------------------------------------- */}
      <footer className="border-t border-white/8">
        <div className="mx-auto flex w-full max-w-[1440px] flex-col gap-4 px-5 py-8 sm:flex-row sm:items-center sm:justify-between sm:px-8 lg:px-12">
          <div className="flex items-center gap-3">
            <BrandMark className="size-6" />
            <span className="telemetry">
              ROSPIN · Romanian Space Initiative
            </span>
          </div>
          <p className="telemetry">
            Technology · Education · Community
          </p>
        </div>
      </footer>

      <Modal
        open={signupOpen}
        onClose={() => setSignupOpen(false)}
        title={t('signup_modal_title')}
        width="lg"
      >
        <SignupForm onDone={() => setSignupOpen(false)} />
      </Modal>
    </div>
  )
}

/* ------------------------------------------------------------------ */

/** Soft dark pool behind a story column so the ribbon never fights the type. */
function SectionScrim({ x }: { x: string }) {
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute inset-0 z-0 hidden lg:block"
      style={{
        background: `radial-gradient(54% 64% at ${x} 48%, rgba(11,11,14,0.88) 0%, rgba(11,11,14,0.6) 40%, rgba(11,11,14,0.16) 70%, rgba(11,11,14,0) 92%)`,
      }}
    />
  )
}

function SpecPlate({
  label,
  value,
  unit,
  note,
}: {
  label: string
  value: string
  unit: string
  note: string
}) {
  return (
    <div className="glass flex flex-col justify-between gap-6 rounded-[14px] px-4 py-4">
      <span className="telemetry">{label}</span>
      <div>
        <p className="flex items-baseline gap-1.5">
          <span className="font-mono text-[1.7rem] leading-none tabular-nums text-ink">
            {value}
          </span>
          <span className="font-mono text-[0.7rem] tracking-[0.1em] text-orb">
            {unit}
          </span>
        </p>
        <p className="mt-2 text-[0.72rem] leading-snug text-ink-3">{note}</p>
      </div>
    </div>
  )
}

function MiniStat({ value, label }: { value: string; label: string }) {
  return (
    <div>
      <p className="font-mono text-[1.15rem] leading-none tabular-nums text-solar">
        {value}
      </p>
      <p className="mt-1.5 text-[0.66rem] leading-tight tracking-[0.04em] text-ink-3">
        {label}
      </p>
    </div>
  )
}
