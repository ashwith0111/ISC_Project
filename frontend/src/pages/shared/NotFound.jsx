import { Link } from 'react-router-dom'
import { homeFor, useAuth } from '../../hooks/useAuth'

export default function NotFound() {
  const { user } = useAuth()
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-3 text-center">
      <p className="text-sm font-semibold text-navy-600">404</p>
      <h1 className="text-xl font-semibold text-slate-900">Page not found</h1>
      <Link to={user ? homeFor(user.role) : '/login'} className="text-sm text-navy-600 hover:underline">Return home</Link>
    </div>
  )
}
