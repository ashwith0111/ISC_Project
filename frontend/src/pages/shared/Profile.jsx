import { KeyRound, Save, ShieldCheck, ShieldOff } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Alert, Badge, Button, Card, Field, Loading, PageHeader, Table, fmtDate } from '../../components/ui'
import { useApi } from '../../hooks/useApi'
import { useAuth } from '../../hooks/useAuth'
import { useToast } from '../../hooks/useToast'
import { Auth, Patient, errorMessage } from '../../services/api'
import PasswordChecklist from '../auth/PasswordChecklist'
import { passwordOk } from '../auth/passwordRules'

function DoctorAccess() {
  const toast = useToast()
  const { data, loading, reload } = useApi(() => Patient.doctors())
  const [busy, setBusy] = useState(null)
  const toggle = async (d) => {
    setBusy(d.doctor_id)
    try {
      if (d.access === 'active') { await Patient.revoke(d.doctor_id); toast.success(`Access revoked for ${d.full_name}`) }
      else { await Patient.grant(d.doctor_id); toast.success(`${d.full_name} can now view your records`) }
      reload()
    } catch (e) { toast.error(await errorMessage(e)) } finally { setBusy(null) }
  }
  return (
    <Card className="mt-6" bodyClass="" title="Doctor access" subtitle="Doctors can see your scans and reports only after you grant explicit permission. You can revoke it at any time.">
      {loading ? <Loading /> : (
        <Table rows={data} rowKey={(d) => d.doctor_id} columns={[
          { key: 'n', header: 'Doctor', render: (d) => <div><p className="font-medium text-slate-900">{d.full_name}</p><p className="text-xs text-slate-500">{d.specialization}</p></div> },
          { key: 's', header: 'Access', render: (d) => d.access === 'active' ? <Badge tone="green">Granted {fmtDate(d.granted_at)}</Badge> : <Badge tone="slate">{d.access === 'revoked' ? 'Revoked' : 'No access'}</Badge> },
          { key: 'a', header: '', className: 'text-right', render: (d) => (
            <Button size="sm" variant={d.access === 'active' ? 'secondary' : 'teal'} icon={d.access === 'active' ? ShieldOff : ShieldCheck}
              loading={busy === d.doctor_id} onClick={() => toggle(d)}>{d.access === 'active' ? 'Revoke' : 'Grant access'}</Button>) },
        ]} />
      )}
    </Card>
  )
}

export default function Profile() {
  const { user, setUser, logout } = useAuth()
  const toast = useToast()
  const navigate = useNavigate()
  const [name, setName] = useState(user.full_name)
  const [pw, setPw] = useState({ current: '', next: '', confirm: '' })
  const [busy, setBusy] = useState(null)
  const [error, setError] = useState(null)

  const saveName = async (e) => {
    e.preventDefault(); setBusy('name')
    try { setUser(await Auth.updateMe({ full_name: name.trim() })); toast.success('Profile updated') } catch (err) { toast.error(await errorMessage(err)) } finally { setBusy(null) }
  }
  const changePw = async (e) => {
    e.preventDefault(); setBusy('pw'); setError(null)
    try {
      await Auth.changePassword({ current_password: pw.current, new_password: pw.next })
      toast.success('Password changed. All sessions were invalidated; please sign in again.')
      await logout(); navigate('/login')
    } catch (err) { setError(await errorMessage(err)) } finally { setBusy(null) }
  }

  return (
    <>
      <PageHeader title={user.role === 'patient' ? 'Profile' : 'Settings'} description="Manage your account details and credentials." />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Account">
          <form onSubmit={saveName} className="space-y-4">
            <Field label="Full name"><input className="input" value={name} onChange={(e) => setName(e.target.value)} /></Field>
            <Field label="Email"><input className="input" value={user.email} disabled /></Field>
            <dl className="grid grid-cols-2 gap-3 text-xs">
              <div><dt className="text-slate-500">Role</dt><dd className="font-medium capitalize">{user.role}</dd></div>
              {user.patient_pseudonym && <div><dt className="text-slate-500">Pseudonymous ID</dt><dd className="font-mono font-medium">{user.patient_pseudonym}</dd></div>}
              {user.license_number && <div><dt className="text-slate-500">Licence</dt><dd className="font-medium">{user.license_number}</dd></div>}
              {user.specialization && <div><dt className="text-slate-500">Specialization</dt><dd className="font-medium">{user.specialization}</dd></div>}
              <div><dt className="text-slate-500">Last sign-in</dt><dd className="font-medium">{fmtDate(user.last_login_at)}</dd></div>
              <div><dt className="text-slate-500">Member since</dt><dd className="font-medium">{fmtDate(user.created_at)}</dd></div>
            </dl>
            <div className="flex justify-end"><Button type="submit" icon={Save} loading={busy === 'name'} disabled={name.trim().length < 2 || name === user.full_name}>Save</Button></div>
          </form>
        </Card>
        <Card title="Change password" subtitle="Stored only as an Argon2id hash. Changing it signs out all sessions.">
          <form onSubmit={changePw} className="space-y-4">
            {error && <Alert tone="red">{error}</Alert>}
            <Field label="Current password"><input type="password" className="input" autoComplete="current-password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></Field>
            <Field label="New password">
              <input type="password" className="input" autoComplete="new-password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} />
              <PasswordChecklist password={pw.next} />
            </Field>
            <Field label="Confirm new password" error={pw.confirm && pw.confirm !== pw.next ? 'Passwords do not match' : null}>
              <input type="password" className="input" autoComplete="new-password" value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} />
            </Field>
            <div className="flex justify-end"><Button type="submit" icon={KeyRound} loading={busy === 'pw'} disabled={!pw.current || !passwordOk(pw.next) || pw.next !== pw.confirm}>Change password</Button></div>
          </form>
        </Card>
      </div>
      {user.role === 'patient' && <DoctorAccess />}
    </>
  )
}
