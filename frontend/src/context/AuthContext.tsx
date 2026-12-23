import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { fetchCurrentUser, loginUser, signupUser } from '../api/auth'
import { ApiError } from '../api/client'
import type { LoginPayload, SignupPayload, UserPublic } from '../types/api'

const TOKEN_STORAGE_KEY = 'krikbuzz_auth_token'

function readStoredToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY)
  } catch {
    return null
  }
}

function writeStoredToken(token: string | null): void {
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token)
    } else {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY)
    }
  } catch {
    // Ignore storage quota/privacy mode failures; session stays in memory.
  }
}

interface AuthContextValue {
  user: UserPublic | null
  token: string | null
  isLoading: boolean
  isAuthenticated: boolean
  sessionError: string | null
  signup: (payload: SignupPayload) => Promise<UserPublic>
  login: (payload: LoginPayload) => Promise<UserPublic>
  logout: () => void
  refreshUser: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => readStoredToken())
  const [user, setUser] = useState<UserPublic | null>(null)
  const [isLoading, setIsLoading] = useState<boolean>(() => readStoredToken() !== null)
  const [sessionError, setSessionError] = useState<string | null>(null)

  const clearSession = useCallback(() => {
    writeStoredToken(null)
    setToken(null)
    setUser(null)
    setSessionError(null)
  }, [])

  const applyAuth = useCallback((nextToken: string, nextUser: UserPublic) => {
    writeStoredToken(nextToken)
    setToken(nextToken)
    setUser(nextUser)
    setSessionError(null)
  }, [])

  const refreshUser = useCallback(async () => {
    const activeToken = readStoredToken() ?? token
    if (!activeToken) {
      setUser(null)
      setIsLoading(false)
      return
    }
    setIsLoading(true)
    try {
      const current = await fetchCurrentUser(activeToken)
      setUser(current)
      setToken(activeToken)
      setSessionError(null)
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        clearSession()
      } else {
        setSessionError(
          error instanceof Error ? error.message : 'Unable to verify your current session.',
        )
      }
    } finally {
      setIsLoading(false)
    }
  }, [clearSession, token])

  useEffect(() => {
    const stored = readStoredToken()
    if (!stored) {
      return
    }
    const controller = new AbortController()
    fetchCurrentUser(stored, controller.signal)
      .then((current) => {
        setUser(current)
        setToken(stored)
        setSessionError(null)
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        if (error instanceof ApiError && error.status === 401) {
          clearSession()
        } else {
          setSessionError(
            error instanceof Error ? error.message : 'Unable to verify your current session.',
          )
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLoading(false)
        }
      })
    return () => controller.abort()
  }, [clearSession])

  const signup = useCallback(
    async (payload: SignupPayload): Promise<UserPublic> => {
      const response = await signupUser(payload)
      applyAuth(response.token, response.user)
      return response.user
    },
    [applyAuth],
  )

  const login = useCallback(
    async (payload: LoginPayload): Promise<UserPublic> => {
      const response = await loginUser(payload)
      applyAuth(response.token, response.user)
      return response.user
    },
    [applyAuth],
  )

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      token,
      isLoading,
      isAuthenticated: Boolean(token && user),
      sessionError,
      signup,
      login,
      logout: clearSession,
      refreshUser,
    }),
    [clearSession, isLoading, login, refreshUser, sessionError, signup, token, user],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used inside <AuthProvider>')
  }
  return ctx
}
