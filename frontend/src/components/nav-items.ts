/** Role-gated navigation. The list is the single source of truth for routes. */

import {
  CalendarDays,
  FileText,
  GraduationCap,
  Newspaper,
  Settings,
  Users,
  Wallet,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'

import type { MessageKey } from '../lib/i18n'
import type { Role } from '../lib/types'

export type NavKey =
  | 'docs'
  | 'staff'
  | 'expenses'
  | 'events'
  | 'courses'
  | 'news'
  | 'admin'

export interface NavItem {
  key: NavKey
  labelKey: MessageKey
  icon: LucideIcon
  /** Any one of these roles unlocks the panel. Empty = everyone. */
  roles: Role[]
}

/**
 * Mirrors the gating in `app.py`:
 * `_render_authenticated_shell` decides which pages a user may see.
 */
export const NAV_ITEMS: NavItem[] = [
  {
    key: 'docs',
    labelKey: 'nav_my_docs',
    icon: FileText,
    roles: ['VOLUNTAR', 'RESPONSABIL_VOLUNTARI', 'COORDONATOR_FILIALA', 'ADMIN'],
  },
  {
    key: 'staff',
    labelKey: 'nav_staff',
    icon: Users,
    roles: ['ADMIN', 'RESPONSABIL_VOLUNTARI', 'COORDONATOR_FILIALA'],
  },
  {
    key: 'expenses',
    labelKey: 'nav_expenses',
    icon: Wallet,
    roles: ['VOLUNTAR', 'COORDONATOR_FILIALA', 'FINANCIAR', 'ADMIN'],
  },
  {
    key: 'events',
    labelKey: 'nav_events',
    icon: CalendarDays,
    roles: [
      'COORDONATOR_FILIALA',
      'STAFF_EVENIMENT',
      'PARTICIPANT',
      'VOLUNTAR',
      'ADMIN',
    ],
  },
  {
    key: 'courses',
    labelKey: 'nav_courses',
    icon: GraduationCap,
    roles: ['EDITOR_CURS', 'PARTICIPANT', 'VOLUNTAR', 'ADMIN'],
  },
  {
    key: 'news',
    labelKey: 'nav_news',
    icon: Newspaper,
    roles: [],
  },
  {
    key: 'admin',
    labelKey: 'nav_admin',
    icon: Settings,
    roles: ['ADMIN'],
  },
]

export function visibleNav(roles: Set<Role>): NavItem[] {
  return NAV_ITEMS.filter(
    (item) =>
      item.roles.length === 0 || item.roles.some((role) => roles.has(role)),
  )
}
