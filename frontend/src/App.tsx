/**
 * ROSPIN Mission Control.
 *
 * One persistent WebGL scene owns the background for every route; the React
 * tree switches between the auth landing, the public onboarding form, and the
 * authenticated workspace.
 */

import { lazy, Suspense, useEffect, useMemo } from 'react'

import { BrandMark } from './components/Brand'
import { LangProvider } from './state/lang'
import { SessionProvider, useSession } from './state/session'
import { ToastProvider } from './state/toast'
import { AuthView } from './views/AuthView'
import { OnboardingView } from './views/OnboardingView'
import { Workspace } from './views/Workspace'
import { sceneDirector } from './lib/scene-director'
import type { SceneMode } from './lib/scene-director'

// three.js is a big dependency; keep it out of the shell's initial chunk.
const SceneRoot = lazy(() =>
  import('./three/SceneRoot').then((module) => ({ default: module.SceneRoot })),
)

export default function App() {
  return (
    <LangProvider>
      <ToastProvider>
        <SessionProvider>
          <Shell />
        </SessionProvider>
      </ToastProvider>
    </LangProvider>
  )
}

function Shell() {
  const { status, user, token } = useSession()

  // `?onboarding=<token>` is read once: the link is opened fresh from a message.
  const onboardingToken = useMemo(
    () => new URLSearchParams(window.location.search).get('onboarding'),
    [],
  )

  const mode: SceneMode = onboardingToken
    ? 'onboarding'
    : status === 'authenticated' && user && token
      ? 'workspace'
      : 'auth'

  useEffect(() => {
    sceneDirector.setMode(mode)
  }, [mode])

  return (
    <>
      <Suspense fallback={null}>
        <SceneRoot />
      </Suspense>
      {/* In the workspace the scene becomes a backdrop: veil it so the
          telemetry panels keep their contrast. */}
      <div
        aria-hidden="true"
        className={
          'pointer-events-none fixed inset-0 z-[5] bg-void/62 transition-opacity duration-700 ease-out ' +
          (mode === 'workspace' ? 'opacity-100' : 'opacity-0')
        }
      />
      <div className="relative z-10">
        {status === 'booting' ? (
          <BootScreen />
        ) : onboardingToken ? (
          <OnboardingView token={onboardingToken} />
        ) : status === 'authenticated' && user && token ? (
          <Workspace />
        ) : (
          <AuthView />
        )}
      </div>
    </>
  )
}

function BootScreen() {
  return (
    <div className="grid min-h-svh place-items-center">
      <div className="flex flex-col items-center gap-4">
        <BrandMark className="size-10" />
        <p className="font-mono text-[0.62rem] tracking-[0.24em] text-ink-3 uppercase">
          ROSPIN · linking telemetry
        </p>
      </div>
    </div>
  )
}
