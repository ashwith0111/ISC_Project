import { LogIn } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Alert, Button, Field } from '../../components/ui'
import { homeFor, useAuth } from '../../hooks/useAuth'
import AuthLayout from '../../layouts/AuthLayout'
import { errorMessage } from '../../services/api'

export default function Login() {
  const { login, notice, setNotice } = useAuth()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const user = await login(email.trim(), password)
      navigate(homeFor(user.role), { replace: true })
    } catch (err) {
      setError(await errorMessage(err, 'Sign-in failed'))
      setPassword('')
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthLayout title="Sign in" subtitle="Patients, doctors and administrators sign in here. Your role decides which portal opens.">
      <form onSubmit={submit} className="space-y-4" noValidate>
        {notice && <Alert tone="blue">{notice} <button type="button" className="ml-1 underline" onClick={() => setNotice(null)}>Dismiss</button></Alert>}
        {error && <Alert tone="red">{error}</Alert>}
        <Field label="Email" htmlFor="email">
          <input id="email" type="email" autoComplete="username" className="input" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </Field>
        <Field label="Password" htmlFor="password">
          <input id="password" type="password" autoComplete="current-password" className="input" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </Field>
        <div className="flex justify-end text-sm">
          <Link to="/forgot-password" className="text-navy-600 hover:underline">Forgot password?</Link>
        </div>
        <Button type="submit" className="w-full" size="lg" icon={LogIn} loading={busy} disabled={!email || !password}>Sign in</Button>
      </form>
      <p className="mt-6 text-center text-sm text-slate-500">
        New patient? <Link to="/register" className="font-medium text-navy-600 hover:underline">Create an account</Link>
      </p>
      <p className="mt-8 text-center text-xs text-slate-400">5 failed attempts lock an account for 15 minutes.</p>
    </AuthLayout>
  )
}
