import { Mail } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Alert, Button, Field } from '../../components/ui'
import AuthLayout from '../../layouts/AuthLayout'
import { Auth, errorMessage } from '../../services/api'

export default function ForgotPassword() {
  const [email, setEmail] = useState('')
  const [done, setDone] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try { setDone((await Auth.forgot(email.trim())).message) } catch (err) { setError(await errorMessage(err)) } finally { setBusy(false) }
  }

  return (
    <AuthLayout title="Reset your password" subtitle="We issue a single-use reset link that expires after 15 minutes.">
      {done ? (
        <div className="space-y-4">
          <Alert tone="green" title="Request received">{done}</Alert>
          <Alert tone="blue" title="Development mode">
            No mail server is configured, so the reset link is printed to the <b>backend console</b>. Only a SHA-256 hash of the token is stored.
          </Alert>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          {error && <Alert tone="red">{error}</Alert>}
          <Field label="Email" htmlFor="email"><input id="email" type="email" className="input" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
          <Button type="submit" className="w-full" size="lg" icon={Mail} loading={busy} disabled={!email}>Send reset link</Button>
        </form>
      )}
      <p className="mt-6 text-center text-sm"><Link to="/login" className="text-navy-600 hover:underline">Back to sign in</Link></p>
    </AuthLayout>
  )
}
