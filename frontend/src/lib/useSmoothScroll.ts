/**
 * Lenis smooth scrolling, wired to GSAP's ticker and ScrollTrigger.
 *
 * Lenis owns the scroll position; GSAP's ticker drives its rAF so every
 * ScrollTrigger and scrub stays in sync with the eased scroll. Disabled entirely
 * when the visitor prefers reduced motion — native scrolling takes over.
 */

import { useEffect } from 'react'
import Lenis from 'lenis'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'

import { prefersReducedMotion } from './scene-director'

gsap.registerPlugin(ScrollTrigger)

export function useSmoothScroll(enabled = true): void {
  useEffect(() => {
    if (!enabled || prefersReducedMotion()) return

    const lenis = new Lenis({
      duration: 1.05,
      smoothWheel: true,
      wheelMultiplier: 1,
      touchMultiplier: 1.6,
      prevent: (node) => {
        if (node === document.body || node === document.documentElement) {
          return false
        }
        if (
          node.hasAttribute('data-lenis-prevent') ||
          node.getAttribute('role') === 'dialog'
        ) {
          return true
        }
        const style = window.getComputedStyle(node)
        const overflowY = style.overflowY
        if (
          (overflowY === 'auto' || overflowY === 'scroll') &&
          node.scrollHeight > node.clientHeight
        ) {
          return true
        }
        return false
      },
    })

    const onScroll = () => ScrollTrigger.update()
    lenis.on('scroll', onScroll)

    // gsap.ticker passes seconds; Lenis expects milliseconds.
    const raf = (time: number) => lenis.raf(time * 1000)
    gsap.ticker.add(raf)
    gsap.ticker.lagSmoothing(0)

    ScrollTrigger.refresh()

    return () => {
      lenis.off('scroll', onScroll)
      gsap.ticker.remove(raf)
      gsap.ticker.lagSmoothing(500, 33)
      lenis.destroy()
    }
  }, [enabled])
}
