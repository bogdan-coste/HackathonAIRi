/**
 * ROSPIN's stylized launch vehicle.
 *
 * Procedural and compact: a lathed fuselage (matte white upper, graphite engine
 * bay), a polished metal nose cone, three swept extruded fins, cyan/yellow/coral
 * trim rings, a flared nozzle with a glowing throat, and an animated exhaust
 * plume that reacts to the launch boost.
 *
 * Local axis: +Y is "up the stack", the nozzle exits at y = -1.04.
 */

import { useEffect, useMemo, useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'

import {
  dampFactor,
  FLIGHT_OFFSET,
  flightState,
  prefersReducedMotion,
  sceneChannels,
} from '../lib/scene-director'

export const ROCKET_HOME = new THREE.Vector3(0.55, -0.22, 0.15)

const TRIM = { cyan: '#00b4f0', yellow: '#ffd23f', coral: '#f2542d' } as const

const PLUME_VERTEX = /* glsl */ `
  uniform float uHalfHeight;
  varying float vAlong;
  varying vec3 vNormalW;
  varying vec3 vViewDir;

  void main() {
    vAlong = clamp((uHalfHeight - position.y) / (uHalfHeight * 2.0), 0.0, 1.0);
    vNormalW = normalize(mat3(modelMatrix) * normal);
    vec4 worldPosition = modelMatrix * vec4(position, 1.0);
    vViewDir = cameraPosition - worldPosition.xyz;
    gl_Position = projectionMatrix * viewMatrix * worldPosition;
  }
`

const PLUME_FRAGMENT = /* glsl */ `
  uniform float uTime;
  uniform float uBoost;
  uniform float uIntensity;
  uniform vec3 uCore;
  uniform vec3 uCyan;
  uniform vec3 uCoral;

  varying float vAlong;
  varying vec3 vNormalW;
  varying vec3 vViewDir;

  void main() {
    vec3 normal = normalize(vNormalW);
    vec3 view = normalize(vViewDir);

    // Soft cylindrical shell: edges brighter, like a real exhaust cone.
    float edge = pow(1.0 - abs(dot(normal, view)), 1.35);

    // Thins out with distance from the nozzle.
    float fade = pow(1.0 - vAlong, 1.7);

    // Combustion flicker: two frequencies so it never looks looped.
    float flicker =
      0.72 +
      0.16 * sin(uTime * 41.0 + vAlong * 17.0) +
      0.12 * sin(uTime * 67.0 - vAlong * 9.0);

    vec3 colour = mix(uCore, uCyan, smoothstep(0.0, 0.52, vAlong));
    colour = mix(colour, uCoral, smoothstep(0.42, 1.0, vAlong));

    float alpha = fade * (0.34 + 0.66 * edge) * flicker;
    alpha *= uIntensity * (1.0 + uBoost * 1.5);
    alpha *= mix(0.55, 1.0, edge);

    if (alpha < 0.004) discard;
    gl_FragColor = vec4(colour, clamp(alpha, 0.0, 1.0));
  }
`

function lathe(profile: ReadonlyArray<readonly [number, number]>, segments = 48) {
  const points = profile.map(([radius, height]) => new THREE.Vector2(radius, height))
  return new THREE.LatheGeometry(points, segments)
}

/** Fuselage: tail cap → barrel → shoulder. White, matte. */
const BODY_PROFILE: ReadonlyArray<readonly [number, number]> = [
  [0.0, -0.86],
  [0.116, -0.86],
  [0.136, -0.8],
  [0.15, -0.6],
  [0.158, -0.3],
  [0.16, 0.0],
  [0.156, 0.3],
  [0.146, 0.52],
  [0.12, 0.66],
  [0.098, 0.72],
]

/** Nose cone: tangent ogive, polished metal. */
const NOSE_PROFILE: ReadonlyArray<readonly [number, number]> = [
  [0.098, 0.72],
  [0.094, 0.76],
  [0.086, 0.8],
  [0.074, 0.845],
  [0.058, 0.886],
  [0.038, 0.922],
  [0.018, 0.948],
  [0.0, 0.962],
]

/** Engine bay + flared nozzle bell. */
const ENGINE_PROFILE: ReadonlyArray<readonly [number, number]> = [
  [0.158, -0.6],
  [0.16, -0.7],
  [0.152, -0.8],
  [0.122, -0.86],
  [0.1, -0.9],
  [0.102, -0.94],
  [0.116, -0.99],
  [0.128, -1.03],
  [0.13, -1.045],
]

function buildFinGeometry(depth: number): THREE.ExtrudeGeometry {
  const shape = new THREE.Shape()
  // Root chord against the body, tip swept back and outward.
  shape.moveTo(0.128, -0.845)
  shape.lineTo(0.452, -0.672)
  shape.lineTo(0.444, -0.512)
  shape.lineTo(0.152, -0.145)
  shape.lineTo(0.128, -0.145)
  shape.closePath()

  const geometry = new THREE.ExtrudeGeometry(shape, {
    depth,
    bevelEnabled: true,
    bevelThickness: 0.004,
    bevelSize: 0.005,
    bevelSegments: 1,
    steps: 1,
  })
  geometry.translate(0, 0, -depth / 2)
  geometry.computeVertexNormals()
  return geometry
}

export function Rocket() {
  const group = useRef<THREE.Group>(null)
  const plumeRef = useRef<THREE.Mesh>(null)
  const plumeMaterial = useRef<THREE.ShaderMaterial>(null)
  const coreRef = useRef<THREE.Mesh>(null)
  const coreMaterial = useRef<THREE.MeshBasicMaterial>(null)
  const throatMaterial = useRef<THREE.MeshStandardMaterial>(null)
  const reduced = useMemo(() => prefersReducedMotion(), [])
  const boost = useRef(0)

  const geometries = useMemo(
    () => ({
      body: lathe(BODY_PROFILE, 56),
      nose: lathe(NOSE_PROFILE, 56),
      engine: lathe(ENGINE_PROFILE, 56),
      fin: buildFinGeometry(0.02),
    }),
    [],
  )

  const plumeUniforms = useMemo(
    () => ({
      uTime: { value: 0 },
      uBoost: { value: 0 },
      uIntensity: { value: 1.2 },
      uHalfHeight: { value: 0.33 },
      uCore: { value: new THREE.Color('#eaffff') },
      uCyan: { value: new THREE.Color(TRIM.cyan) },
      uCoral: { value: new THREE.Color(TRIM.coral) },
    }),
    [],
  )

  useEffect(
    () => () => {
      for (const geometry of Object.values(geometries)) geometry.dispose()
    },
    [geometries],
  )

  useFrame((state, delta) => {
    const node = group.current
    if (!node) return

    const dt = Math.min(delta, 0.1)
    const elapsed = state.clock.elapsedTime
    const dim = sceneChannels.dim
    const envelope = sceneChannels.boostEnvelope()
    boost.current += (envelope - boost.current) * dampFactor(9, dt)

    const jitter = reduced ? 0 : 1
    const vibration = 0.0042 * jitter

    // Micro-thruster vibration, then the boost lunge along the stack axis.
    const aspect = state.size.width / Math.max(state.size.height, 1)
    const narrow = THREE.MathUtils.clamp((1.05 - aspect) / 0.6, 0, 1)

    // Scroll flight: surge up and toward the camera along the stack axis.
    const flight = flightState.progress
    const rush = flightState.velocity

    // Portrait: smaller, nudged right and down, clear of the headline.
    const baseX =
      ROCKET_HOME.x + dim * 0.9 + narrow * 0.8 + flight * FLIGHT_OFFSET.x
    const baseY =
      ROCKET_HOME.y +
      dim * 5.6 +
      boost.current * 0.62 -
      narrow * 0.55 +
      flight * FLIGHT_OFFSET.y
    const baseZ = ROCKET_HOME.z - dim * 1.4 + flight * FLIGHT_OFFSET.z

    node.position.set(
      baseX + Math.sin(elapsed * 37.1) * vibration,
      baseY + Math.sin(elapsed * 43.7) * vibration * 1.2,
      baseZ + Math.cos(elapsed * 29.3) * vibration,
    )

    // Continuous attitude banking, a pitch-up under boost, and a steeper
    // bank plus nose-down pitch as the flight advances.
    const bank = reduced ? 0 : 1
    node.rotation.z =
      Math.sin(elapsed * 0.62) * 0.1 * bank - boost.current * 0.09 - flight * 0.2
    node.rotation.x =
      Math.sin(elapsed * 0.47) * 0.055 * bank -
      boost.current * 0.06 +
      flight * 0.18
    node.rotation.y = Math.sin(elapsed * 0.33) * 0.07 * bank
    node.scale.setScalar((1 - narrow * 0.26) * (1 + flight * 0.1))

    const fadeOut = Math.max(0, 1 - dim * 1.25)

    // Throttle opens with progress and leans into peak motion.
    const throttle = 1 + flight * 0.85 + rush * 0.55

    if (plumeMaterial.current) {
      plumeMaterial.current.uniforms.uTime.value = elapsed
      plumeMaterial.current.uniforms.uBoost.value = boost.current
      plumeMaterial.current.uniforms.uIntensity.value =
        (0.9 + Math.sin(elapsed * 18.0) * 0.05) * fadeOut * throttle
    }

    // The flame stretches out of the bell rather than glowing in place.
    if (plumeRef.current) {
      const stretch = 1 + flight * 0.8 + rush * 0.15
      plumeRef.current.scale.set(1 + flight * 0.22, stretch, 1 + flight * 0.22)
      plumeRef.current.position.y = -1.04 - 0.33 * stretch
    }

    if (coreRef.current) {
      const coreStretch = 1 + flight * 0.9
      coreRef.current.scale.set(1 + flight * 0.3, coreStretch, 1 + flight * 0.3)
      coreRef.current.position.y = -1.06 - 0.2 * coreStretch
    }

    if (coreMaterial.current) {
      coreMaterial.current.opacity =
        (0.55 + flight * 0.35 + rush * 0.15) * fadeOut
    }

    if (throatMaterial.current) {
      throatMaterial.current.emissiveIntensity =
        (2.4 + boost.current * 7) * fadeOut * (1 + flight * 1.6 + rush * 1.1)
      throatMaterial.current.opacity = fadeOut
    }
  })

  return (
    <group ref={group} position={ROCKET_HOME.toArray()}>
      {/* ---------------- fuselage ---------------- */}
      <mesh geometry={geometries.body} castShadow>
        <meshStandardMaterial
          color="#dfe5ec"
          metalness={0.14}
          roughness={0.52}
          envMapIntensity={1.05}
        />
      </mesh>

      {/* Polished nose cone. */}
      <mesh geometry={geometries.nose}>
        <meshStandardMaterial
          color="#b9c2cc"
          metalness={0.98}
          roughness={0.16}
          envMapIntensity={1.6}
        />
      </mesh>

      {/* Graphite engine bay + nozzle bell. */}
      <mesh geometry={geometries.engine}>
        <meshStandardMaterial
          color="#24262c"
          metalness={0.62}
          roughness={0.44}
          envMapIntensity={1.2}
        />
      </mesh>

      {/* Graphite collar that separates the two paint schemes. */}
      <mesh position={[0, 0.58, 0]}>
        <cylinderGeometry args={[0.127, 0.14, 0.05, 48, 1, true]} />
        <meshStandardMaterial
          color="#2b2e35"
          metalness={0.55}
          roughness={0.4}
        />
      </mesh>

      {/* ---------------- tricolor hull trim ---------------- */}
      {(
        [
          [0.12, TRIM.cyan],
          [0.26, TRIM.yellow],
          [0.4, TRIM.coral],
        ] as const
      ).map(([height, colour]) => (
        <mesh key={height} position={[0, height, 0]} rotation={[Math.PI / 2, 0, 0]}>
          <torusGeometry args={[0.159, 0.0095, 8, 56]} />
          <meshStandardMaterial
            color={colour}
            emissive={colour}
            emissiveIntensity={0.55}
            metalness={0.35}
            roughness={0.3}
            toneMapped={false}
          />
        </mesh>
      ))}

      {/* Cyan stripe down the sunward side of the barrel. */}
      <mesh position={[0, 0.02, 0.159]} rotation={[0, 0, 0]}>
        <boxGeometry args={[0.05, 0.86, 0.006]} />
        <meshStandardMaterial
          color={TRIM.cyan}
          emissive={TRIM.cyan}
          emissiveIntensity={0.35}
          metalness={0.35}
          roughness={0.34}
        />
      </mesh>

      {/* ---------------- three swept fins ---------------- */}
      {[0, 1, 2].map((index) => (
        <group key={index} rotation={[0, (index * Math.PI * 2) / 3, 0]}>
          <mesh geometry={geometries.fin} castShadow>
            <meshStandardMaterial
              color="#2b2e35"
              metalness={0.7}
              roughness={0.38}
              envMapIntensity={1.3}
            />
          </mesh>
        </group>
      ))}

      {/* ---------------- nozzle + plume ---------------- */}
      <mesh position={[0, -0.995, 0]} rotation={[Math.PI / 2, 0, 0]}>
        <ringGeometry args={[0.052, 0.096, 40]} />
        <meshStandardMaterial
          ref={throatMaterial}
          color="#071018"
          emissive={TRIM.cyan}
          emissiveIntensity={2.4}
          side={THREE.DoubleSide}
          transparent
          toneMapped={false}
        />
      </mesh>

      <mesh ref={plumeRef} position={[0, -1.37, 0]}>
        <cylinderGeometry args={[0.116, 0.018, 0.66, 28, 6, true]} />
        <shaderMaterial
          ref={plumeMaterial}
          vertexShader={PLUME_VERTEX}
          fragmentShader={PLUME_FRAGMENT}
          uniforms={plumeUniforms}
          transparent
          depthWrite={false}
          side={THREE.DoubleSide}
          blending={THREE.AdditiveBlending}
        />
      </mesh>

      {/* Bright core so the exhaust reads even against the bright ribbon. */}
      <mesh ref={coreRef} position={[0, -1.26, 0]}>
        <cylinderGeometry args={[0.042, 0.004, 0.4, 16, 4, true]} />
        <meshBasicMaterial
          ref={coreMaterial}
          color="#f4feff"
          transparent
          opacity={0.55}
          depthWrite={false}
          blending={THREE.AdditiveBlending}
          toneMapped={false}
        />
      </mesh>
    </group>
  )
}
