import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { Auth, getToken, setToken, setUnauthorizedHandler, tokenExpiry } from '../services/api'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(!!getToken())
  const [expiresAt, setExpiresAt] = useState(() => tokenExpiry())
  const [notice, setNotice] = useState(null)
  const timer = useRef(null)

  const clear = useCallback((message) => {
    setToken(null)
    setUser(null)
    setExpiresAt(null)
    clearTimeout(timer.current)
    if (message) setNotice(message)
  }, [])

  // Schedule automatic sign-out at JWT expiry
  useEffect(() => {
    clearTimeout(timer.current)
    if (expiresAt) {
      const ms = expiresAt - Date.now()
      if (ms <= 0) clear('Your session has expired. Please sign in again.')
      else timer.current = setTimeout(() => clear('Your session has expired. Please sign in again.'), ms)
    }
    return () => clearTimeout(timer.current)
  }, [expiresAt, clear])

  useEffect(() => {
    setUnauthorizedHandler((err) => clear(err?.response?.data?.detail || 'Your session is no longer valid.'))
    if (!getToken()) return
    Auth.me().then(setUser).catch(() => clear()).finally(() => setLoading(false))
  }, [clear])

  const login = useCallback(async (email, password) => {
    const res = await Auth.login(email, password)
    setToken(res.access_token)
    setExpiresAt(new Date(res.expires_at).getTime())
    setUser(res.user)
    setNotice(null)
    return res.user
  }, [])

  const logout = useCallback(async () => {
    try { await Auth.logout() } catch { /* token may already be invalid */ }
    clear()
  }, [clear])

  const value = useMemo(() => ({
    user, loading, expiresAt, notice, setNotice, login, logout, setUser,
    refresh: () => Auth.me().then(setUser),
  }), [user, loading, expiresAt, notice, login, logout])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export const useAuth = () => useContext(AuthContext)

export const homeFor = (role) => ({ patient: '/patient', doctor: '/doctor', admin: '/admin' }[role] || '/login')
