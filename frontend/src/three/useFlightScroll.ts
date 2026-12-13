/**
 * Binds the landing page scroll to the rocket's flight.
 *
 * One GSAP tween drives `flightState.progress` from 0 to 1 across the story
 * section with `scrub: 1.2`, so the timeline trails the scrollbar by about a
 * second — the lag is what gives the launch its weight. The camera, the rocket
 * and the ribbon all read this single value, and every one of their flight
 * terms is multiplied by it, so `progress === 0` reproduces the resting hero
 * framing exactly.
 */

import { useEffect } from 'react'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'

import { flightState, prefersReducedMotion } from '../lib/scene-director'

gsap.registerPlugin(ScrollTrigger)

const SCRUB_SECONDS = 1.2

export function useFlightScroll(selector = '[data-story]'): void {
  useEffect(() => {
    const trigger = document.querySelector(selector)

    if (!trigger || prefersReducedMotion()) {
      flightState.progress = 0
      flightState.velocity = 0
      return
    }

    const tween = gsap.to(flightState, {
      progress: 1,
      ease: 'none',
      scrollTrigger: {
        trigger,
        start: 'top 85%',
        end: 'bottom bottom',
        scrub: SCRUB_SECONDS,
      },
    })

    return () => {
      tween.scrollTrigger?.kill()
      tween.kill()
      flightState.progress = 0
      flightState.velocity = 0
    }
  }, [selector])
}
