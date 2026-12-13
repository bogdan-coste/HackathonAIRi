/**
 * The one-way channel between the React application and the WebGL scene.
 *
 * Two kinds of state live here:
 *
 * 1. `sceneDirector` — React-visible mode (auth landing vs. logged-in
 *    workspace). Components subscribe with `useSyncExternalStore`.
 * 2. `sceneChannels` — high-frequency values (scroll progress, scan pulses)
 *    that the render loop reads directly. Writing them must NOT re-render
 *    React: a pulse happens on every chat message and every PDF operation.
 */

export type SceneMode = 'auth' | 'workspace' | 'onboarding'

export type PulseKind = 'chat' | 'generate' | 'upload' | 'download'

interface DirectorSnapshot {
  mode: SceneMode
  /** Bumped on every mode change so effects can react to repeats. */
  revision: number
}

let snapshot: DirectorSnapshot = { mode: 'auth', revision: 0 }
const listeners = new Set<() => void>()

export const sceneDirector = {
  subscribe(listener: () => void): () => void {
    listeners.add(listener)
    return () => {
      listeners.delete(listener)
    }
  },
  getSnapshot(): DirectorSnapshot {
    return snapshot
  },
  getServerSnapshot(): DirectorSnapshot {
    return snapshot
  },
  setMode(mode: SceneMode): void {
    if (snapshot.mode === mode) return
    snapshot = { mode, revision: snapshot.revision + 1 }
    for (const listener of listeners) listener()
  },
}

/**
 * Scroll-scrubbed flight state.
 *
 * `progress` is tweened by the GSAP ScrollTrigger timeline in
 * `three/useFlightScroll.ts` with `scrub: 1.2`, so it trails the scrollbar by
 * about a second. `velocity` is derived per frame in the camera rig and shared
 * with the rocket and the ribbon for the peak-motion accents.
 *
 * Both stay at 0 at the top of the page, which is what keeps the resting hero
 * framing identical.
 */
export const flightState = {
  progress: 0,
  velocity: 0,
}

/**
 * How far the rocket travels at full flight.
 *
 * The ribbon reads the same vector, which is what keeps its start welded to the
 * thruster: the trail can never drift away from the bell and expose its cut
 * cross-section.
 */
export const FLIGHT_OFFSET = { x: 0.3, y: 0.6, z: 0.55 } as const

/** Mutable channels read inside `useFrame`; never trigger a render. */
export const sceneChannels = {
  /** 0 at the top of the auth story, 1 at the bottom. */
  authProgress: 0,
  /** 0 = full hero, 1 = ambient workspace backdrop. Tweened by GSAP. */
  dim: 0,
  /** `performance.now()` of the most recent pulse, or -1. */
  lastPulseAt: -1,
  lastPulseKind: 'chat' as PulseKind,
  /** `performance.now()` of the last launch boost, or -1. */
  lastBoostAt: -1,

  firePulse(kind: PulseKind): void {
    sceneChannels.lastPulseKind = kind
    sceneChannels.lastPulseAt = performance.now()
  },

  /** "Enter with this account" fires a 0.7 s boost before the workspace. */
  fireBoost(): void {
    sceneChannels.lastBoostAt = performance.now()
  },

  /** 0 → 1 → 0 over 0.7 s; 0 when no boost is in flight. */
  boostEnvelope(): number {
    if (sceneChannels.lastBoostAt < 0) return 0
    const age = (performance.now() - sceneChannels.lastBoostAt) / 1000
    if (age < 0 || age > 0.7) return 0
    const t = age / 0.7
    // Snap to full thrust, then ease out as the camera follows through.
    return t < 0.22 ? t / 0.22 : Math.pow(1 - (t - 0.22) / 0.78, 1.35)
  },

  /** Seconds since the last pulse; `Infinity` when none has fired. */
  pulseAge(): number {
    if (sceneChannels.lastPulseAt < 0) return Number.POSITIVE_INFINITY
    return (performance.now() - sceneChannels.lastPulseAt) / 1000
  },
}

/**
 * 0 → 1 envelope for a pulse: rises fast, decays over `duration` seconds.
 * Returns 0 when no pulse is in flight.
 */
export function pulseEnvelope(duration = 2.6): number {
  const age = sceneChannels.pulseAge()
  if (!Number.isFinite(age) || age < 0 || age > duration) return 0
  const t = age / duration
  // Sharp attack (first 12%), exponential-ish decay over the rest.
  if (t < 0.12) return t / 0.12
  return Math.pow(1 - (t - 0.12) / 0.88, 1.6)
}

const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)'

export function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || !window.matchMedia) return false
  return window.matchMedia(REDUCED_MOTION_QUERY).matches
}

/** Frame-rate independent damping factor (threejs-animation guidance). */
export function dampFactor(lambda: number, delta: number): number {
  return 1 - Math.exp(-lambda * delta)
}
