/**
 * Geometric 4-point sparkles and depth particles.
 *
 * The stars are drawn analytically in the fragment shader — a 4-pointed star is
 * an SDF over `gl_PointCoord`, so there is no sprite texture and the points stay
 * crisp at any zoom. Colours are the ROSPIN graphic palette.
 */

import { useMemo, useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'

import { sceneChannels } from '../lib/scene-director'

const PALETTE = ['#00b4f0', '#ffd23f', '#f2542d'] as const

const STAR_VERTEX = /* glsl */ `
  attribute float aSize;
  attribute float aPhase;
  attribute vec3 aColor;

  uniform float uTime;
  uniform float uPixelRatio;

  varying vec3 vColor;
  varying float vTwinkle;

  void main() {
    vColor = aColor;
    vTwinkle = 0.55 + 0.45 * sin(uTime * 0.9 + aPhase);

    vec3 transformed = position;
    // Slow vertical drift keeps the field alive without moving anything fast.
    transformed.y += sin(uTime * 0.16 + aPhase) * 0.35;
    transformed.x += cos(uTime * 0.11 + aPhase * 1.7) * 0.25;

    vec4 mvPosition = modelViewMatrix * vec4(transformed, 1.0);
    gl_PointSize = aSize * uPixelRatio * (26.0 / max(-mvPosition.z, 0.001));
    gl_Position = projectionMatrix * mvPosition;
  }
`

const STAR_FRAGMENT = /* glsl */ `
  varying vec3 vColor;
  varying float vTwinkle;

  void main() {
    vec2 uv = gl_PointCoord * 2.0 - 1.0;
    float radius = length(uv);
    if (radius > 1.0) discard;

    // Four spikes at 0, 90, 180, 270 degrees.
    float angle = atan(uv.y, uv.x);
    float starRadius = 0.09 + 0.91 * pow(abs(cos(2.0 * angle)), 7.0);

    float body = 1.0 - smoothstep(starRadius * 0.82, starRadius, radius);
    float core = 1.0 - smoothstep(0.0, 0.20, radius);

    float alpha = (body * 0.85 + core * 0.55) * vTwinkle;
    if (alpha < 0.012) discard;

    gl_FragColor = vec4(vColor, alpha);
  }
`

const DUST_VERTEX = /* glsl */ `
  attribute float aSize;
  attribute vec3 aColor;

  uniform float uTime;
  uniform float uPixelRatio;

  varying vec3 vColor;
  varying float vAlpha;

  void main() {
    vColor = aColor;
    vAlpha = 0.14 + 0.16 * (0.5 + 0.5 * sin(uTime * 0.5 + position.x));

    vec3 transformed = position;
    transformed.y += sin(uTime * 0.09 + position.z) * 0.6;

    vec4 mvPosition = modelViewMatrix * vec4(transformed, 1.0);
    gl_PointSize = aSize * uPixelRatio * (40.0 / max(-mvPosition.z, 0.001));
    gl_Position = projectionMatrix * mvPosition;
  }
`

const DUST_FRAGMENT = /* glsl */ `
  varying vec3 vColor;
  varying float vAlpha;

  void main() {
    float radius = length(gl_PointCoord * 2.0 - 1.0);
    if (radius > 1.0) discard;
    float alpha = pow(1.0 - radius, 2.2) * vAlpha;
    if (alpha < 0.004) discard;
    gl_FragColor = vec4(vColor, alpha);
  }
`

interface FieldOptions {
  count: number
  innerRadius: number
  outerRadius: number
  sizeMin: number
  sizeMax: number
  /** Spread the field flat across the hero, or evenly in a shell. */
  flatten?: number
}

function buildField({
  count,
  innerRadius,
  outerRadius,
  sizeMin,
  sizeMax,
  flatten = 1,
}: FieldOptions) {
  const positions = new Float32Array(count * 3)
  const colors = new Float32Array(count * 3)
  const sizes = new Float32Array(count)
  const phases = new Float32Array(count)
  const color = new THREE.Color()

  for (let index = 0; index < count; index += 1) {
    const u = Math.random() * 2 - 1
    const phi = Math.random() * Math.PI * 2
    const radius = innerRadius + Math.random() * (outerRadius - innerRadius)
    const planar = Math.sqrt(Math.max(0, 1 - u * u))

    positions[index * 3] = Math.cos(phi) * planar * radius
    positions[index * 3 + 1] = u * radius * flatten
    positions[index * 3 + 2] = Math.sin(phi) * planar * radius

    color.set(PALETTE[Math.floor(Math.random() * PALETTE.length)])
    colors[index * 3] = color.r
    colors[index * 3 + 1] = color.g
    colors[index * 3 + 2] = color.b

    sizes[index] = sizeMin + Math.random() * (sizeMax - sizeMin)
    phases[index] = Math.random() * Math.PI * 2
  }

  return { positions, colors, sizes, phases }
}

export function Sparkles() {
  const group = useRef<THREE.Group>(null)

  const stars = useMemo(
    () =>
      buildField({
        count: 120,
        innerRadius: 3.8,
        outerRadius: 17,
        sizeMin: 2.2,
        sizeMax: 6.2,
        flatten: 0.85,
      }),
    [],
  )

  const dust = useMemo(
    () =>
      buildField({
        count: 260,
        innerRadius: 7,
        outerRadius: 30,
        sizeMin: 2.5,
        sizeMax: 9,
      }),
    [],
  )

  const starUniforms = useMemo(
    () => ({
      uTime: { value: 0 },
      uPixelRatio: { value: Math.min(window.devicePixelRatio || 1, 2) },
    }),
    [],
  )

  const dustUniforms = useMemo(
    () => ({
      uTime: { value: 0 },
      uPixelRatio: { value: Math.min(window.devicePixelRatio || 1, 2) },
    }),
    [],
  )

  useFrame((state) => {
    const elapsed = state.clock.elapsedTime
    starUniforms.uTime.value = elapsed
    dustUniforms.uTime.value = elapsed

    if (group.current) {
      const drift = 1 - sceneChannels.dim * 0.7
      group.current.rotation.y = elapsed * 0.012 * drift
    }
  })

  return (
    <group ref={group}>
      <points frustumCulled={false}>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" args={[stars.positions, 3]} />
          <bufferAttribute attach="attributes-aColor" args={[stars.colors, 3]} />
          <bufferAttribute attach="attributes-aSize" args={[stars.sizes, 1]} />
          <bufferAttribute attach="attributes-aPhase" args={[stars.phases, 1]} />
        </bufferGeometry>
        <shaderMaterial
          vertexShader={STAR_VERTEX}
          fragmentShader={STAR_FRAGMENT}
          uniforms={starUniforms}
          transparent
          depthWrite={false}
          blending={THREE.AdditiveBlending}
        />
      </points>

      <points frustumCulled={false}>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" args={[dust.positions, 3]} />
          <bufferAttribute attach="attributes-aColor" args={[dust.colors, 3]} />
          <bufferAttribute attach="attributes-aSize" args={[dust.sizes, 1]} />
        </bufferGeometry>
        <shaderMaterial
          vertexShader={DUST_VERTEX}
          fragmentShader={DUST_FRAGMENT}
          uniforms={dustUniforms}
          transparent
          depthWrite={false}
          blending={THREE.AdditiveBlending}
        />
      </points>
    </group>
  )
}
