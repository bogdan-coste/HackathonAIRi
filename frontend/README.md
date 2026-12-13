# ROSPIN Mission Control — frontend

The React workspace that replaces the Streamlit UI. It talks to the same FastAPI
backend in `src/hackathon/api` over HTTP; no Python is imported directly.

- **React 19 + TypeScript + Vite 8**
- **Tailwind CSS v4** (design tokens in `src/index.css`)
- **React Three Fiber + three.js** for the rocket/ribbon scene (`src/three/`)
- **@react-three/postprocessing** for bloom
- **GSAP + ScrollTrigger + Lenis** for the scroll choreography
- **Lucide** icons, **self-hosted** Chakra Petch + JetBrains Mono (`public/fonts`, `src/fonts.css`)

## Run it locally

Two processes. Start the API first.

### 1. Backend (repo root)

```bash
# Windows PowerShell
$env:PYTHONPATH="src"; .venv\Scripts\python.exe -m uvicorn hackathon.api.main:app --port 8001 --reload
```

```bash
# macOS / Linux
PYTHONPATH=src uv run uvicorn hackathon.api.main:app --port 8001 --reload
```

The API listens on **8001** because this repo's `.env` already reserves 8000 for
another local app (`API_PORT=8001`).

### 2. Frontend (this folder)

```bash
cd frontend
npm install      # first run only
npm run dev      # http://localhost:5173
```

Open <http://localhost:5173>. On the landing page pick a demo account and press
**Intră cu contul selectat**; the seeded users are listed in the root README.

### Production build

```bash
cd frontend
npm run build    # tsc -b && vite build → dist/
npm run preview  # serves dist/ on http://localhost:4173
```

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `VITE_API_URL` | `http://localhost:8001` | Base URL of the FastAPI server |

Set it in `frontend/.env.local` when the API runs elsewhere:

```bash
VITE_API_URL=http://localhost:8001
```

CORS is already configured for `http://localhost:5173` and
`http://127.0.0.1:5173` in `src/hackathon/api/core/config.py`
(`DEFAULT_ALLOWED_ORIGINS`). Override with `ALLOWED_ORIGINS` if you serve the
frontend from another origin.

## Layout

```
src/
  App.tsx              routes: auth landing · onboarding link · workspace
  lib/
    api.ts             typed client for every backend route
    types.ts           TypeScript mirrors of the Pydantic schemas
    i18n.ts            Romanian/English catalogue
    labels.ts          branch, role, document and status formatting
    scene-director.ts  React ⇄ WebGL channel (mode, scroll progress, scan pulses)
    useResource.ts     fetch/loading/error hook with one silent retry
  state/               session, language, toasts
  components/          chrome (rail, mission bar, chat drawer) and the UI kit
  views/               one file per role-gated panel
  three/               CubeSat, shader Earth, orbit ring, starfield, camera rig
```

## The scene

`src/three/SceneRoot.tsx` owns a single `<Canvas>` for the whole app.

- **`Rocket.tsx`** — procedurally built 3U-era launch vehicle: lathed fuselage
  (matte white over a graphite engine bay), polished nose cone, three extruded
  swept fins, cyan/yellow/coral trim rings, a glowing nozzle throat and a shader
  exhaust plume. It banks continuously, carries a micro-thruster vibration, and
  lunges forward for 0.7 s when someone presses **Intră cu contul selectat**.
- **`TricolorRibbon.tsx`** — the Earth globe is gone. A `CatmullRomCurve3` S-curve
  is extruded into three flush-joined beveled bands (cyan · yellow · coral) with a
  dark bezel behind them, flowing out from behind the thruster across the viewport.
- **`Sparkles.tsx`** — geometric 4-point stars and depth particles drawn
  analytically in the fragment shader (no sprite textures), in the same palette.

Choreography: **Lenis** owns the scroll and feeds GSAP's ticker. Two scroll
channels drive the scene:

- `sceneChannels.authProgress` (raw) banks the camera along the trajectory.
- `flightState.progress` is driven by a GSAP ScrollTrigger timeline with
  `scrub: 1.2` (`src/three/useFlightScroll.ts`), so it trails the scrollbar by
  about a second. The camera reads its rate of change as `flightState.velocity`.

The flight sequence: as the page scrolls, the rocket surges along
`FLIGHT_OFFSET` (up and toward the camera) with a steeper bank and nose-down
pitch, its plume stretches and the nozzle brightens; the ribbon follows the same
vector so its start stays welded to the thruster while it widens, bows toward the
camera and arcs down, filling the viewport. The camera dollies in, rolls and opens
its lens (fov 34 → 40), and bloom lifts from 0.45 during peak motion.

Every flight term is multiplied by `progress`, so at the top of the page the
resting hero framing is bit-for-bit what it was. Once signed in, GSAP tweens the
rig back and the rocket departs, leaving the ribbon as a quiet backdrop;
`sceneChannels.dim` drives that recede. `sceneChannels.firePulse(kind)` still
flashes the scene on every PDF action and chat message.

`<EffectComposer>` adds one `<Bloom intensity={0.45} luminanceThreshold={0.8} mipmapBlur />`
so the thruster and ribbon highlights glow without washing out the bands.

Everything is procedural: the environment map is baked from a gradient with
`PMREMGenerator`, and the ribbon/fin geometry is generated at runtime. No model or
texture downloads. `prefers-reduced-motion` disables Lenis, the parallax, the
banking and the entrance choreography.

`prefers-reduced-motion` freezes the parallax, the orbital drift and the scroll
choreography.

## Keyboard and motion notes

Every control is reachable by Tab with a visible focus ring; dialogs close on
Escape and restore focus; the chat drawer is a labelled `role="dialog"`.
