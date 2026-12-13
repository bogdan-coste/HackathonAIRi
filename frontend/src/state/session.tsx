import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from 'react'
import type { ReactNode } from 'react'

import { ApiError, TOKEN_STORAGE_KEY, auth } from '../lib/api'
import { STAFF_ROLES } from '../lib/types'
import type { Role, SignupRequest, UserPublic } from '../lib/types'

type SessionStatus = 'booting' | 'anonymous' | 'authenticated'

interface SessionValue {
  status: SessionStatus
  token: string | null
  user: UserPublic | null
  roles: Set<Role>
  isStaff: boolean
  isAdmin: boolean
  login: (identifier: string, password: string) => Promise<UserPublic>
  demoLogin: (username: string) => Promise<UserPublic>
  signup: (payload: SignupRequest) => Promise<UserPublic>
  logout: () => Promise<void>
  refreshUser: () => Promise<void>
  hasRole: (...roles: Role[]) => boolean
}

const SessionContext = createContext<SessionValue | null>(null)

function readStoredToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY)
  } catch {
    return null
  }
}

function writeStoredToken(token: string | null): void {
  try {
    if (token) window.localStorage.setItem(TOKEN_STORAGE_KEY, token)
    else window.localStorage.removeItem(TOKEN_STORAGE_KEY)
  } catch {
    // Private-mode browsers can refuse storage; the in-memory session still works.
  }
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<SessionStatus>('booting')
  const [token, setToken] = useState<string | null>(null)
  const [user, setUser] = useState<UserPublic | null>(null)

  // Restore a stored session once, and verify it against the API.
  useEffect(() => {
    const stored = readStoredToken()
    if (!stored) {
      setStatus('anonymous')
      return
    }

    let cancelled = false
    setToken(stored)

    auth
      .me(stored)
      .then((profile) => {
        if (cancelled) return
        setUser(profile)
        setStatus('authenticated')
      })
      .catch(() => {
        if (cancelled) return
        writeStoredToken(null)
        setToken(null)
        setUser(null)
        setStatus('anonymous')
      })

    return () => {
      cancelled = true
    }
  }, [])

  const adopt = useCallback((nextToken: string, nextUser: UserPublic) => {
    writeStoredToken(nextToken)
    setToken(nextToken)
    setUser(nextUser)
    setStatus('authenticated')
  }, [])

  const login = useCallback(
    async (identifier: string, password: string) => {
      const result = await auth.login(identifier, password)
      adopt(result.access_token, result.user)
      return result.user
    },
    [adopt],
  )

  const demoLogin = useCallback(
    async (username: string) => {
      const result = await auth.demoLogin(username)
      adopt(result.access_token, result.user)
      return result.user
    },
    [adopt],
  )

  const signup = useCallback(async (payload: SignupRequest) => {
    const created = await auth.signup(payload)
    return created
  }, [])

  const logout = useCallback(async () => {
    const current = token
    writeStoredToken(null)
    setToken(null)
    setUser(null)
    setStatus('anonymous')
    if (current) {
      try {
        await auth.logout(current)
      } catch {
        // The local session is already gone; a stale server token expires on its own.
      }
    }
  }, [token])

  const refreshUser = useCallback(async () => {
    if (!token) return
    try {
      setUser(await auth.me(token))
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        writeStoredToken(null)
        setToken(null)
        setUser(null)
        setStatus('anonymous')
      }
    }
  }, [token])

  const roles = useMemo(() => {
    const set = new Set<Role>()
    for (const entry of user?.roles ?? []) set.add(entry.role)
    return set
  }, [user])

  const value = useMemo<SessionValue>(
    () => ({
      status,
      token,
      user,
      roles,
      isStaff: [...STAFF_ROLES].some((role) => roles.has(role)),
      isAdmin: roles.has('ADMIN'),
      login,
      demoLogin,
      signup,
      logout,
      refreshUser,
      hasRole: (...wanted: Role[]) => wanted.some((role) => roles.has(role)),
    }),
    [status, token, user, roles, login, demoLogin, signup, logout, refreshUser],
  )

  return (
    <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
  )
}

export function useSession(): SessionValue {
  const value = useContext(SessionContext)
  if (!value) {
    throw new Error('useSession must be used inside <SessionProvider>')
  }
  return value
}

/** The authenticated token, for components that only render when logged in. */
export function useToken(): string {
  const { token } = useSession()
  if (!token) throw new Error('useToken requires an authenticated session')
  return token
}
