/**
 * The single WebGL canvas behind the whole application.
 *
 * Auth/onboarding: the rocket sits in the hero lane, the tricolor ribbon sweeps
 * out from behind its thruster across the viewport, and scrolling flies the
 * camera around the ship along the trajectory.
 *
 * Workspace: the rocket departs, the camera settles back, and the ribbon is left
 * as an unobtrusive ambient backdrop behind the panels.
 *
 * One canvas, one renderer, one loop. GSAP owns the mode transitions and the
 * launch boost; `useFrame` owns damping, banking and the orbital drift.
 */

import { useEffect, useMemo, useRef, useSyncExternalStore } from 'react'
import type { RefObject } from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { Bloom, EffectComposer } from '@react-three/postprocessing'
import type { BloomEffect } from 'postprocessing'
import gsap from 'gsap'
import * as THREE from 'three'

import { Rocket } from './Rocket'
import { Sparkles } from './Sparkles'
import { TricolorRibbon } from './TricolorRibbon'
import {
  dampFactor,
  flightState,
  prefersReducedMotion,
  sceneChannels,
  sceneDirector,
} from '../lib/scene-director'
import type { SceneMode } from '../lib/scene-director'

/** Camera targets per mode; GSAP tweens between them. */
const MODE_RIG: Record<
  SceneMode,
  { x: number; y: number; z: number; lookY: number; dim: number }
> = {
  auth: { x: 0, y: 0.2, z: 5.2, lookY: -0.35, dim: 0 },
  onboarding: { x: 0, y: 0.3, z: 5.8, lookY: -0.45, dim: 0.4 },
  workspace: { x: 1.1, y: 0.75, z: 7.6, lookY: -0.15, dim: 1 },
}

const rig = { ...MODE_RIG.auth }

/* ------------------------------------------------------------------ *
 * Procedural environment map
 * ------------------------------------------------------------------ */

/**
 * Bakes a small gradient environment (cold cyan sky, warm solar bounce) into a
 * PMREM so the polished nose cone and the ribbon's sheen have something to
 * reflect. Generated locally — no HDR download.
 */
function ProceduralEnvironment() {
  const { gl, scene } = useThree()

  useEffect(() => {
    const canvas = document.createElement('canvas')
    canvas.width = 512
    canvas.height = 256
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const sky = ctx.createLinearGradient(0, 0, 0, 256)
    sky.addColorStop(0, '#0a1220')
    sky.addColorStop(0.42, '#0d2a3d')
    sky.addColorStop(0.55, '#131a22')
    sky.addColorStop(1, '#050508')
    ctx.fillStyle = sky
    ctx.fillRect(0, 0, 512, 256)

    const key = ctx.createRadialGradient(120, 58, 0, 120, 58, 98)
    key.addColorStop(0, 'rgba(255, 250, 232, 1)')
    key.addColorStop(0.36, 'rgba(255, 235, 180, 0.5)')
    key.addColorStop(1, 'rgba(255, 235, 180, 0)')
    ctx.fillStyle = key
    ctx.fillRect(0, 0, 512, 256)

    const cyan = ctx.createRadialGradient(414, 122, 0, 414, 122, 138)
    cyan.addColorStop(0, 'rgba(0, 180, 240, 0.9)')
    cyan.addColorStop(1, 'rgba(0, 180, 240, 0)')
    ctx.fillStyle = cyan
    ctx.fillRect(0, 0, 512, 256)

    const coral = ctx.createRadialGradient(300, 236, 0, 300, 236, 110)
    coral.addColorStop(0, 'rgba(242, 84, 45, 0.55)')
    coral.addColorStop(1, 'rgba(242, 84, 45, 0)')
    ctx.fillStyle = coral
    ctx.fillRect(0, 0, 512, 256)

    const texture = new THREE.CanvasTexture(canvas)
    texture.mapping = THREE.EquirectangularReflectionMapping
    texture.colorSpace = THREE.SRGBColorSpace

    const pmrem = new THREE.PMREMGenerator(gl)
    const target = pmrem.fromEquirectangular(texture)
    scene.environment = target.texture

    texture.dispose()
    pmrem.dispose()

    return () => {
      scene.environment = null
      target.dispose()
    }
  }, [gl, scene])

  return null
}

/* ------------------------------------------------------------------ *
 * Camera
 * ------------------------------------------------------------------ */

function CameraRig({
  bloom,
}: {
  bloom: RefObject<BloomEffect | null>
}) {
  const { camera } = useThree()
  const pointer = useRef({ x: 0, y: 0 })
  const previousFlight = useRef(0)
  const reduced = useMemo(() => prefersReducedMotion(), [])
  const lookAt = useMemo(() => new THREE.Vector3(), [])

  useEffect(() => {
    if (reduced) return
    const onPointerMove = (event: PointerEvent) => {
      pointer.current.x = (event.clientX / window.innerWidth) * 2 - 1
      pointer.current.y = (event.clientY / window.innerHeight) * 2 - 1
    }
    window.addEventListener('pointermove', onPointerMove, { passive: true })
    return () => window.removeEventListener('pointermove', onPointerMove)
  }, [reduced])

  useFrame((state, delta) => {
    const dt = Math.min(delta, 0.1)
    const scroll = sceneChannels.authProgress
    const dim = sceneChannels.dim
    const boost = sceneChannels.boostEnvelope()
    const parallax = reduced ? 0 : 1 - dim * 0.6

    // Scroll banks the camera around the rocket along the ribbon.
    const bankAngle = scroll * 0.55
    const orbitX = Math.sin(bankAngle) * 1.7
    const orbitZ = (Math.cos(bankAngle) - 1) * 1.7

    const drift = reduced ? 0 : Math.sin(state.clock.elapsedTime * 0.11) * 0.05

    // Portrait viewports get a wider, lower framing so the rocket clears the type.
    const aspect = state.size.width / Math.max(state.size.height, 1)
    const narrow = THREE.MathUtils.clamp((1.05 - aspect) / 0.6, 0, 1)

    // --- flight impulse ------------------------------------------------
    // GSAP's scrubbed timeline owns `progress`; `velocity` is its rate of
    // change, which is what the peak-motion accents follow.
    const flight = flightState.progress
    const rawRush = Math.abs(flight - previousFlight.current) / Math.max(dt, 1e-3)
    previousFlight.current = flight
    flightState.velocity +=
      (Math.min(1, rawRush * 1.8) - flightState.velocity) * dampFactor(7, dt)
    const rush = flightState.velocity

    const targetX = rig.x + orbitX + pointer.current.x * 0.4 * parallax + drift
    const targetY =
      rig.y +
      scroll * 0.34 +
      Math.sin(scroll * Math.PI) * 0.3 +
      boost * 0.28 +
      flight * 0.5
    const targetZ =
      rig.z +
      orbitZ +
      scroll * 0.5 -
      boost * 0.95 +
      narrow * 1.15 -
      flight * 0.55 +
      rush * 0.08

    const targetLookY =
      rig.lookY -
      scroll * 0.26 +
      boost * 0.5 +
      narrow * 0.72 +
      flight * 0.34
    const targetLookX = -scroll * 0.62

    const damping = dampFactor(2.4, dt)
    camera.position.x += (targetX - camera.position.x) * damping
    camera.position.y += (targetY - camera.position.y) * damping
    camera.position.z += (targetZ - camera.position.z) * damping

    lookAt.set(targetLookX, targetLookY, 0)
    camera.lookAt(lookAt)

    // Banking roll: a slow lean into the turn as the ship accelerates.
    if (flight > 0.001 || rush > 0.001) {
      camera.rotateZ(-flight * 0.085 - rush * 0.03)
    }

    // The lens opens as the rocket runs: a wider fov sells the acceleration.
    if (camera instanceof THREE.PerspectiveCamera) {
      const nextFov = 34 + flight * 6 + rush * 2.5
      if (Math.abs(camera.fov - nextFov) > 0.01) {
        camera.fov += (nextFov - camera.fov) * dampFactor(4.5, dt)
        camera.updateProjectionMatrix()
      }
    }

    // Gentle bloom lift while the flight is moving.
    if (bloom.current) {
      bloom.current.intensity = 0.45 + flight * 0.3 + rush * 0.35
    }
  })

  return null
}

/* ------------------------------------------------------------------ *
 * Scene
 * ------------------------------------------------------------------ */

function SceneContents({ bloom }: { bloom: RefObject<BloomEffect | null> }) {
  return (
    <>
      <ProceduralEnvironment />
      <CameraRig bloom={bloom} />

      <ambientLight intensity={0.42} color="#48627a" />
      {/* Key light from the upper left, warm. */}
      <directionalLight
        position={[-6.2, 4.6, 6.4]}
        intensity={2.15}
        color="#fff3dd"
      />
      {/* Cyan fill from the lower left. */}
      <directionalLight
        position={[5.6, -2.6, 4.2]}
        intensity={0.85}
        color="#00b4f0"
      />
      {/* Solar rim from the right so the fins catch the tricolor light. */}
      <directionalLight
        position={[7.2, 1.8, -2.4]}
        intensity={0.7}
        color="#ffd23f"
      />

      <Sparkles />
      <TricolorRibbon />
      <Rocket />
    </>
  )
}

export function SceneRoot() {
  const snapshot = useSyncExternalStore(
    sceneDirector.subscribe,
    sceneDirector.getSnapshot,
    sceneDirector.getServerSnapshot,
  )
  const mode = snapshot.mode
  const bloom = useRef<BloomEffect | null>(null)

  useEffect(() => {
    const preset = MODE_RIG[mode]
    const reduced = prefersReducedMotion()
    const duration = reduced ? 0.01 : 1.7

    const cameraTween = gsap.to(rig, {
      x: preset.x,
      y: preset.y,
      z: preset.z,
      lookY: preset.lookY,
      duration,
      ease: 'power3.inOut',
      overwrite: 'auto',
    })
    const dimTween = gsap.to(sceneChannels, {
      dim: preset.dim,
      duration,
      ease: 'power2.inOut',
      overwrite: 'auto',
    })

    return () => {
      cameraTween.kill()
      dimTween.kill()
    }
  }, [mode])

  return (
    <div
      className="pointer-events-none fixed inset-0 z-0"
      aria-hidden="true"
      data-scene-mode={mode}
    >
      <Canvas
        dpr={[1, 1.9]}
        camera={{ position: [0, 0.2, 5.2], fov: 34, near: 0.1, far: 160 }}
        gl={{
          antialias: false,
          alpha: true,
          powerPreference: 'high-performance',
        }}
        onCreated={({ gl }) => {
          gl.toneMapping = THREE.ACESFilmicToneMapping
          gl.toneMappingExposure = 1.05
          gl.setClearColor(0x000000, 0)
        }}
      >
        <SceneContents bloom={bloom} />
        <EffectComposer multisampling={4}>
          <Bloom
            ref={bloom}
            intensity={0.45}
            luminanceThreshold={0.8}
            mipmapBlur
            radius={0.7}
          />
        </EffectComposer>
      </Canvas>
    </div>
  )
}
