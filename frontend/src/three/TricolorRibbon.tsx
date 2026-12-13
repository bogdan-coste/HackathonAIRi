/**
 * The tricolor ribbon: a sweeping S-curve through space, extruded as three
 * flush-joined beveled bands (cyan · yellow · coral) with a dark frame behind.
 *
 * The Earth globe and its graticule are gone. This is the whole backdrop: one
 * graphic gesture that reads as a launch trajectory.
 */

import { useEffect, useMemo, useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'

import {
  FLIGHT_OFFSET,
  flightState,
  pulseEnvelope,
  sceneChannels,
} from '../lib/scene-director'

export const TRICOLOR = {
  cyan: '#00b4f0',
  yellow: '#ffd23f',
  coral: '#f2542d',
  frame: '#0b0b0e',
} as const

/**
 * Control points for the trajectory. The curve leaves the frame from behind the
 * rocket's nozzle (top right), drops through the lower half, climbs the left
 * edge, and exits past the top-left corner.
 */
const TRACK: ReadonlyArray<readonly [number, number, number]> = [
  [0.7, -1.3, -1.2],
  [0.42, -2.08, -1.26],
  [-0.6, -2.5, -1.31],
  [-1.85, -2.32, -1.32],
  [-2.78, -1.62, -1.3],
  [-3.02, -0.7, -1.27],
  [-2.62, 0.08, -1.24],
  [-1.78, 0.6, -1.22],
  [-0.9, 0.78, -1.21],
  [0.2, 0.9, -1.18],
  [1.2, 1.4, -1.14],
  [3.2, 4.6, -1.0],
]

/** Width of a single band, before the taper. */
const BAND_WIDTH = 0.19
const THICKNESS = 0.014
const BEVEL = 0.005
const SEGMENTS = 220
const TAPER_START = 1
const TAPER_END = 0.72
const WAVE = 0.2

const WORLD_Z = new THREE.Vector3(0, 0, 1)
const WORLD_Y = new THREE.Vector3(0, 1, 0)

interface RibbonGeometryOptions {
  /** Band index along the binormal: -1, 0 or +1 (adjacent, flush-joined). */
  lane?: number
  /** Extra width added on both sides (used by the dark frame). */
  grow?: number
  /** Push the strip back along its own surface normal. */
  depthOffset?: number
}

function buildRibbonGeometry(
  curve: THREE.CatmullRomCurve3,
  { lane = 0, grow = 0, depthOffset = 0 }: RibbonGeometryOptions = {},
): THREE.BufferGeometry {
  const width = BAND_WIDTH + grow
  const halfWidth = width / 2
  const halfThick = THICKNESS / 2
  const bevel = Math.min(BEVEL, halfWidth * 0.8, halfThick * 0.9)

  // Chamfered rectangle: the bevel is what gives each band its crisp edge.
  const profile: Array<[number, number]> = [
    [-halfWidth + bevel, halfThick],
    [halfWidth - bevel, halfThick],
    [halfWidth, halfThick - bevel],
    [halfWidth, -halfThick + bevel],
    [halfWidth - bevel, -halfThick],
    [-halfWidth + bevel, -halfThick],
    [-halfWidth, -halfThick + bevel],
    [-halfWidth, halfThick - bevel],
  ]

  const ring = profile.length
  const positions = new Float32Array((SEGMENTS + 1) * ring * 3)
  const normals = new Float32Array((SEGMENTS + 1) * ring * 3)
  // 0 at the thruster, 1 at the far tail — the flight shader's only input.
  const along = new Float32Array((SEGMENTS + 1) * ring)
  const indices: number[] = []

  const point = new THREE.Vector3()
  const tangent = new THREE.Vector3()
  const across = new THREE.Vector3()
  const surfaceNormal = new THREE.Vector3()
  const vertex = new THREE.Vector3()

  for (let step = 0; step <= SEGMENTS; step += 1) {
    const t = step / SEGMENTS
    curve.getPointAt(t, point)
    curve.getTangentAt(t, tangent)
    tangent.normalize()

    // A stable frame: width across the view plane, thickness along depth.
    across.crossVectors(tangent, WORLD_Z)
    if (across.lengthSq() < 1e-6) across.crossVectors(tangent, WORLD_Y)
    across.normalize()
    surfaceNormal.crossVectors(across, tangent).normalize()

    const taper = THREE.MathUtils.lerp(TAPER_START, TAPER_END, t)
    const wave = Math.sin(t * Math.PI * 3.2) * WAVE
    const laneOffset = lane * BAND_WIDTH * taper
    const centre = point
      .clone()
      .addScaledVector(surfaceNormal, wave + depthOffset)

    for (let index = 0; index < ring; index += 1) {
      const [u, v] = profile[index]
      vertex
        .copy(centre)
        .addScaledVector(across, u * taper + laneOffset)
        .addScaledVector(surfaceNormal, v * taper)

      const offset = (step * ring + index) * 3
      positions[offset] = vertex.x
      positions[offset + 1] = vertex.y
      positions[offset + 2] = vertex.z
      normals[offset] = surfaceNormal.x
      normals[offset + 1] = surfaceNormal.y
      normals[offset + 2] = surfaceNormal.z
      along[step * ring + index] = t
    }
  }

  for (let step = 0; step < SEGMENTS; step += 1) {
    for (let index = 0; index < ring; index += 1) {
      const next = (index + 1) % ring
      const a = step * ring + index
      const b = step * ring + next
      const c = (step + 1) * ring + next
      const d = (step + 1) * ring + index
      indices.push(a, b, c, a, c, d)
    }
  }

  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3))
  geometry.setAttribute('normal', new THREE.BufferAttribute(normals, 3))
  geometry.setAttribute('aAlong', new THREE.BufferAttribute(along, 1))
  geometry.setIndex(indices)
  geometry.computeBoundingSphere()
  return geometry
}

/** Resting emissive strength of each band, restored as the scene re-emerges. */
const BAND_EMISSIVE = { cyan: 0.52, yellow: 0.46, coral: 0.5 } as const

export function TricolorRibbon() {
  const groupRef = useRef<THREE.Group>(null)
  const frameMaterial = useRef<THREE.MeshStandardMaterial>(null)
  const pulseRef = useRef<THREE.Mesh>(null)
  const pulseMaterial = useRef<THREE.MeshStandardMaterial>(null)
  const cyanMaterial = useRef<THREE.MeshStandardMaterial>(null)
  const yellowMaterial = useRef<THREE.MeshStandardMaterial>(null)
  const coralMaterial = useRef<THREE.MeshStandardMaterial>(null)

  const curve = useMemo(
    () =>
      new THREE.CatmullRomCurve3(
        TRACK.map(([x, y, z]) => new THREE.Vector3(x, y, z)),
        false,
        'catmullrom',
        0.5,
      ),
    [],
  )

  const geometries = useMemo(
    () => ({
      frame: buildRibbonGeometry(curve, { grow: 0.038, depthOffset: -0.014 }),
      cyan: buildRibbonGeometry(curve, { lane: -1 }),
      yellow: buildRibbonGeometry(curve, { lane: 0 }),
      coral: buildRibbonGeometry(curve, { lane: 1 }),
    }),
    [curve],
  )

  const flightUniform = useMemo(() => ({ value: 0 }), [])

  /**
   * The ribbon is built once. The scroll flight is applied in the vertex
   * shader instead of being rebuilt: `aAlong` (0 at the thruster, 1 at the
   * tail) drives a widening, a bow toward the camera and a parabolic drop,
   * all scaled by `uFlight`.
   */
  useEffect(() => {
    const patch = (material: THREE.MeshStandardMaterial | null) => {
      if (!material) return
      material.onBeforeCompile = (shader) => {
        shader.uniforms.uFlight = flightUniform
        shader.vertexShader =
          'uniform float uFlight;\nattribute float aAlong;\n' +
          shader.vertexShader
        shader.vertexShader = shader.vertexShader.replace(
          '#include <begin_vertex>',
          [
            '#include <begin_vertex>',
            'transformed.x *= 1.0 + uFlight * 0.1 * aAlong;',
            'transformed.z += uFlight * 0.65 * sin(aAlong * 3.14159265);',
            'transformed.y -= uFlight * 0.45 * aAlong * aAlong;',
          ].join('\n'),
        )
      }
      material.needsUpdate = true
    }

    patch(frameMaterial.current)
    patch(cyanMaterial.current)
    patch(yellowMaterial.current)
    patch(coralMaterial.current)
  }, [flightUniform])

  useEffect(
    () => () => {
      for (const geometry of Object.values(geometries)) geometry.dispose()
    },
    [geometries],
  )

  useFrame((state) => {
    const elapsed = state.clock.elapsedTime
    const pulse = pulseEnvelope(2.4)
    const dim = sceneChannels.dim

    const flight = flightState.progress
    const rush = flightState.velocity

    // Signed in: slides away into a quiet backdrop.
    // In flight: drops, sweeps toward the camera and widens to fill the frame.
    if (groupRef.current) {
      // The trail is welded to the bell: it follows the same flight vector as
      // the rocket, then pushes a little further forward for depth.
      groupRef.current.position.x = -dim * 1.7 + flight * FLIGHT_OFFSET.x
      groupRef.current.position.y =
        -dim * 1.15 + flight * FLIGHT_OFFSET.y - flight * 0.12
      groupRef.current.position.z =
        -dim * 0.5 + flight * FLIGHT_OFFSET.z + flight * 0.35
      groupRef.current.scale.set(
        1 + flight * 0.22,
        1 + flight * 0.14,
        1 + flight * 0.3,
      )
    }

    flightUniform.value = flight * (1 + rush * 0.3)

    const sheen = (1 - dim * 0.72) * (1 + flight * 0.6 + rush * 0.25)
    if (cyanMaterial.current) {
      cyanMaterial.current.emissiveIntensity = BAND_EMISSIVE.cyan * sheen
    }
    if (yellowMaterial.current) {
      yellowMaterial.current.emissiveIntensity = BAND_EMISSIVE.yellow * sheen
    }
    if (coralMaterial.current) {
      coralMaterial.current.emissiveIntensity = BAND_EMISSIVE.coral * sheen
    }

    if (pulseRef.current) {
      const t = (elapsed * (0.055 + flight * 0.12)) % 1
      curve.getPointAt(t, pulseRef.current.position)
      pulseRef.current.scale.setScalar(1 + pulse * 0.9)
    }
    if (pulseMaterial.current) {
      pulseMaterial.current.emissiveIntensity = (1.6 + pulse * 5) * (1 - dim * 0.85)
    }
  })

  return (
    <group ref={groupRef}>
      {/* Dark bezel: wider, a hair behind, so every band gets a crisp edge. */}
      <mesh geometry={geometries.frame} renderOrder={0}>
        <meshStandardMaterial
          ref={frameMaterial}
          color={TRICOLOR.frame}
          metalness={0.55}
          roughness={0.62}
          envMapIntensity={0.6}
        />
      </mesh>

      <mesh geometry={geometries.cyan} renderOrder={1}>
        <meshStandardMaterial
          ref={cyanMaterial}
          color={TRICOLOR.cyan}
          emissive={TRICOLOR.cyan}
          emissiveIntensity={0.52}
          metalness={0.2}
          roughness={0.42}
          envMapIntensity={1.3}
        />
      </mesh>

      <mesh geometry={geometries.yellow} renderOrder={1}>
        <meshStandardMaterial
          ref={yellowMaterial}
          color={TRICOLOR.yellow}
          emissive={TRICOLOR.yellow}
          emissiveIntensity={0.46}
          metalness={0.2}
          roughness={0.42}
          envMapIntensity={1.3}
        />
      </mesh>

      <mesh geometry={geometries.coral} renderOrder={1}>
        <meshStandardMaterial
          ref={coralMaterial}
          color={TRICOLOR.coral}
          emissive={TRICOLOR.coral}
          emissiveIntensity={0.5}
          metalness={0.2}
          roughness={0.42}
          envMapIntensity={1.3}
        />
      </mesh>

      {/* A highlight travelling the trajectory — the ribbon's pulse. */}
      <mesh ref={pulseRef} renderOrder={2}>
        <sphereGeometry args={[0.035, 16, 12]} />
        <meshStandardMaterial
          ref={pulseMaterial}
          color="#e8fbff"
          emissive={TRICOLOR.cyan}
          emissiveIntensity={2}
          toneMapped={false}
        />
      </mesh>

      <RibbonKnots curve={curve} />
    </group>
  )
}

/** Four-point node markers where the trajectory crosses a milestone. */
function RibbonKnots({ curve }: { curve: THREE.CatmullRomCurve3 }) {
  const points = useMemo(
    () => [0.18, 0.42, 0.66, 0.92].map((t) => curve.getPointAt(t)),
    [curve],
  )

  return (
    <group>
      {points.map((point, index) => (
        <mesh
          key={index}
          position={point}
          rotation={[0, 0, Math.PI / 4]}
          renderOrder={3}
        >
          <ringGeometry args={[0.052, 0.066, 4, 1]} />
          <meshStandardMaterial
            color={index % 2 === 0 ? TRICOLOR.cyan : TRICOLOR.yellow}
            emissive={index % 2 === 0 ? TRICOLOR.cyan : TRICOLOR.yellow}
            emissiveIntensity={0.9}
            toneMapped={false}
            side={THREE.DoubleSide}
          />
        </mesh>
      ))}
    </group>
  )
}
