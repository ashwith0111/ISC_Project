import { UserPlus } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Alert, Button, Field } from '../../components/ui'
import { homeFor, useAuth } from '../../hooks/useAuth'
import { useToast } from '../../hooks/useToast'
import AuthLayout from '../../layouts/AuthLayout'
import { Auth, errorMessage } from '../../services/api'
import PasswordChecklist from './PasswordChecklist'
import { passwordOk } from './passwordRules'

export default function Register() {
  const { login } = useAuth()
  const toast = useToast()
  const navigate = useNavigate()
  const [f, setF] = useState({ full_name: '', email: '', password: '', confirm: '', date_of_birth: '', sex: '' })
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  const mismatch = f.confirm && f.confirm !== f.password
  const valid = f.full_name.trim().length >= 2 && f.email && passwordOk(f.password) && f.password === f.confirm

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await Auth.register({
        full_name: f.full_name.trim(), email: f.email.trim(), password: f.password,
        date_of_birth: f.date_of_birth || null, sex: f.sex || null,
      })
      const user = await login(f.email.trim(), f.password)
      toast.success('Account created. Your password is stored only as an Argon2id hash.')
      navigate(homeFor(user.role), { replace: true })
    } catch (err) {
      setError(await errorMessage(err, 'Registration failed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthLayout title="Create a patient account" subtitle="Doctor and administrator accounts are issued by an administrator.">
      <form onSubmit={submit} className="space-y-4" noValidate>
        {error && <Alert tone="red">{error}</Alert>}
        <Field label="Full name" htmlFor="name"><input id="name" className="input" value={f.full_name} onChange={set('full_name')} autoComplete="name" /></Field>
        <Field label="Email" htmlFor="email"><input id="email" type="email" className="input" value={f.email} onChange={set('email')} autoComplete="email" /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Date of birth" htmlFor="dob"><input id="dob" type="date" className="input" value={f.date_of_birth} onChange={set('date_of_birth')} max={new Date().toISOString().slice(0, 10)} /></Field>
          <Field label="Sex" htmlFor="sex">
            <select id="sex" className="input" value={f.sex} onChange={set('sex')}>
              <option value="">Prefer not to say</option><option value="female">Female</option><option value="male">Male</option><option value="other">Other</option>
            </select>
          </Field>
        </div>
        <Field label="Password" htmlFor="pw">
          <input id="pw" type="password" className="input" value={f.password} onChange={set('password')} autoComplete="new-password" />
          <PasswordChecklist password={f.password} />
        </Field>
        <Field label="Confirm password" htmlFor="pw2" error={mismatch ? 'Passwords do not match' : null}>
          <input id="pw2" type="password" className="input" value={f.confirm} onChange={set('confirm')} autoComplete="new-password" />
        </Field>
        <Button type="submit" className="w-full" size="lg" icon={UserPlus} loading={busy} disabled={!valid}>Create account</Button>
      </form>
      <p className="mt-6 text-center text-sm text-slate-500">Already registered? <Link to="/login" className="font-medium text-navy-600 hover:underline">Sign in</Link></p>
    </AuthLayout>
  )
}
