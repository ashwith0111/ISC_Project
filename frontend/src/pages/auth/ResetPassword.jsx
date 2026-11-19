import { KeyRound } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Alert, Button, Field } from '../../components/ui'
import AuthLayout from '../../layouts/AuthLayout'
import { Auth, errorMessage } from '../../services/api'
import PasswordChecklist from './PasswordChecklist'
import { passwordOk } from './passwordRules'

export default function ResetPassword() {
  const [params] = useSearchParams()
  const token = params.get('token') || ''
  const [pw, setPw] = useState('')
  const [confirm, setConfirm] = useState('')
  const [done, setDone] = useState(false)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try { await Auth.reset(token, pw); setDone(true) } catch (err) { setError(await errorMessage(err)) } finally { setBusy(false) }
  }

  return (
    <AuthLayout title="Choose a new password">
      {!token ? <Alert tone="red">This reset link is missing its token.</Alert> : done ? (
        <Alert tone="green" title="Password updated">Your password has been reset. <Link to="/login" className="font-medium underline">Sign in</Link></Alert>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          {error && <Alert tone="red">{error}</Alert>}
          <Field label="New password" htmlFor="pw">
            <input id="pw" type="password" className="input" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" />
            <PasswordChecklist password={pw} />
          </Field>
          <Field label="Confirm password" htmlFor="pw2" error={confirm && confirm !== pw ? 'Passwords do not match' : null}>
            <input id="pw2" type="password" className="input" value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" />
          </Field>
          <Button type="submit" className="w-full" size="lg" icon={KeyRound} loading={busy} disabled={!passwordOk(pw) || pw !== confirm}>Reset password</Button>
        </form>
      )}
    </AuthLayout>
  )
}
