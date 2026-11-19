import { Ban, CheckCircle2, LockOpen, Search, UserPlus } from 'lucide-react'
import { useState } from 'react'
import { Alert, Badge, Button, Card, ErrorState, Field, Loading, Modal, PageHeader, Table, fmtDate } from '../../components/ui'
import { useApi } from '../../hooks/useApi'
import { useAuth } from '../../hooks/useAuth'
import { useToast } from '../../hooks/useToast'
import { Admin, errorMessage } from '../../services/api'
import PasswordChecklist from '../auth/PasswordChecklist'
import { passwordOk } from '../auth/passwordRules'

const EMPTY = { full_name: '', email: '', password: '', role: 'doctor', license_number: '', specialization: 'Radiology' }

function CreateUser({ open, onClose, onCreated }) {
  const toast = useToast()
  const [f, setF] = useState(EMPTY)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setError(null)
    try {
      const body = { ...f, license_number: f.role === 'doctor' ? f.license_number : null, specialization: f.role === 'doctor' ? f.specialization : null }
      await Admin.createUser(body)
      toast.success(`${f.role} account created`); setF(EMPTY); onCreated(); onClose()
    } catch (err) { setError(await errorMessage(err)) } finally { setBusy(false) }
  }
  return (
    <Modal open={open} onClose={onClose} title="Create account">
      <form onSubmit={submit} className="space-y-4">
        {error && <Alert tone="red">{error}</Alert>}
        <Field label="Role">
          <select className="input" value={f.role} onChange={set('role')}>
            <option value="doctor">Doctor</option><option value="admin">Administrator</option><option value="patient">Patient</option>
          </select>
        </Field>
        <Field label="Full name"><input className="input" value={f.full_name} onChange={set('full_name')} /></Field>
        <Field label="Email"><input type="email" className="input" value={f.email} onChange={set('email')} /></Field>
        {f.role === 'doctor' && (
          <div className="grid grid-cols-2 gap-3">
            <Field label="Licence number"><input className="input" value={f.license_number} onChange={set('license_number')} /></Field>
            <Field label="Specialization"><input className="input" value={f.specialization} onChange={set('specialization')} /></Field>
          </div>
        )}
        <Field label="Initial password"><input type="password" className="input" autoComplete="new-password" value={f.password} onChange={set('password')} /><PasswordChecklist password={f.password} /></Field>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" icon={UserPlus} loading={busy} disabled={!f.full_name || !f.email || !passwordOk(f.password) || (f.role === 'doctor' && !f.license_number)}>Create</Button>
        </div>
      </form>
    </Modal>
  )
}

export default function AdminUsers() {
  const { user: me } = useAuth()
  const toast = useToast()
  const [role, setRole] = useState('')
  const [q, setQ] = useState('')
  const { data, loading, error, reload } = useApi(() => Admin.users({ role: role || undefined, q: q || undefined }), [role, q])
  const [creating, setCreating] = useState(false)
  const [busy, setBusy] = useState(null)

  const update = async (u, body, msg) => {
    setBusy(u.id)
    try { await Admin.updateUser(u.id, body); toast.success(msg); reload() } catch (e) { toast.error(await errorMessage(e)) } finally { setBusy(null) }
  }

  return (
    <>
      <PageHeader title="Users" description="Manage accounts and roles. Every change is recorded in the tamper-evident audit log."
        actions={<Button icon={UserPlus} onClick={() => setCreating(true)}>Create account</Button>} />
      <Card bodyClass="" title="All accounts" action={
        <div className="flex gap-2">
          <select className="input w-36" value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="">All roles</option><option value="patient">Patients</option><option value="doctor">Doctors</option><option value="admin">Admins</option>
          </select>
          <div className="relative"><Search className="pointer-events-none absolute top-2.5 left-2.5 h-4 w-4 text-slate-400" />
            <input className="input w-52 pl-8" placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        </div>}>
        {loading ? <Loading /> : error ? <div className="p-5"><ErrorState message={error} onRetry={reload} /></div> : (
          <Table rows={data} columns={[
            { key: 'n', header: 'User', render: (u) => <div><p className="font-medium text-slate-900">{u.full_name}</p><p className="text-xs text-slate-500">{u.email}</p></div> },
            { key: 'r', header: 'Role', render: (u) => <Badge tone={u.role === 'admin' ? 'amber' : u.role === 'doctor' ? 'teal' : 'blue'}>{u.role}</Badge> },
            { key: 'id', header: 'Identifier', render: (u) => <span className="font-mono text-xs">{u.patient_pseudonym || u.license_number || '–'}</span> },
            { key: 's', header: 'Status', render: (u) => (
              <div className="flex flex-wrap gap-1">
                {u.is_active ? <Badge tone="green">Active</Badge> : <Badge tone="red">Disabled</Badge>}
                {u.locked && <Badge tone="amber">Locked</Badge>}
              </div>) },
            { key: 'l', header: 'Last sign-in', render: (u) => <span className="text-xs">{fmtDate(u.last_login_at)}</span> },
            { key: 'a', header: '', className: 'text-right', render: (u) => (
              <div className="flex justify-end gap-1.5">
                {u.locked && <Button size="sm" variant="secondary" icon={LockOpen} loading={busy === u.id} onClick={() => update(u, { unlock: true }, 'Account unlocked')}>Unlock</Button>}
                {u.id !== me.id && (u.is_active
                  ? <Button size="sm" variant="secondary" icon={Ban} loading={busy === u.id} onClick={() => update(u, { is_active: false }, 'Account disabled')}>Disable</Button>
                  : <Button size="sm" variant="secondary" icon={CheckCircle2} loading={busy === u.id} onClick={() => update(u, { is_active: true }, 'Account enabled')}>Enable</Button>)}
              </div>) },
          ]} />
        )}
      </Card>
      <CreateUser open={creating} onClose={() => setCreating(false)} onCreated={reload} />
    </>
  )
}
