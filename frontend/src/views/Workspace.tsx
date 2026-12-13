/** The authenticated workspace: rail, mission bar, panel, comms drawer. */

import { useMemo, useState } from 'react'

import { ChatDrawer } from '../components/ChatDrawer'
import { NavRail, NavStrip } from '../components/NavRail'
import { TopBar } from '../components/TopBar'
import { visibleNav } from '../components/nav-items'
import type { NavKey } from '../components/nav-items'
import { useSession } from '../state/session'
import { useLang } from '../state/lang'
import { AdminView } from './AdminView'
import { CoursesView } from './CoursesView'
import { EventsView } from './EventsView'
import { ExpensesView } from './ExpensesView'
import { MyDocumentsView } from './MyDocumentsView'
import { NewsView } from './NewsView'
import { StaffView } from './StaffView'

export function Workspace() {
  const { roles, logout } = useSession()
  const { t } = useLang()

  const items = useMemo(() => visibleNav(roles), [roles])
  const [requested, setRequested] = useState<NavKey | null>(null)

  const active: NavKey = useMemo(() => {
    if (requested && items.some((item) => item.key === requested)) {
      return requested
    }
    return items[0]?.key ?? 'news'
  }, [items, requested])

  const panel = (() => {
    switch (active) {
      case 'docs':
        return <MyDocumentsView />
      case 'staff':
        return <StaffView />
      case 'expenses':
        return <ExpensesView />
      case 'events':
        return <EventsView />
      case 'courses':
        return <CoursesView />
      case 'news':
        return <NewsView />
      case 'admin':
        return <AdminView />
      default:
        return null
    }
  })()

  return (
    <div className="relative flex min-h-svh">
      <NavRail items={items} active={active} onSelect={setRequested} />

      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar onSignOut={() => void logout()} />
        <NavStrip items={items} active={active} onSelect={setRequested} />

        <main className="flex-1 px-4 py-5 sm:px-6 lg:px-8 lg:py-7">
          <div className="mx-auto w-full max-w-[80rem]">
            <div key={active} className="animate-[none]">
              {panel}
            </div>

            <p className="mt-10 border-t border-white/8 pt-4 font-mono text-[0.58rem] tracking-[0.14em] text-ink-3 uppercase">
              ROSPIN · Technology · Education · Community
            </p>
          </div>
        </main>
      </div>

      <ChatDrawer />
      <span className="sr-only">{t('app_suffix')}</span>
    </div>
  )
}
