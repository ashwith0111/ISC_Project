import { Plus, ShieldOff } from 'lucide-react'
import { useState } from 'react'
import { Badge, Button, Card, EmptyState, ErrorState, Field, Loading, PageHeader, Table, fmtDate } from '../../components/ui'
import { useApi } from '../../hooks/useApi'
import { useToast } from '../../hooks/useToast'
import { Admin, errorMessage } from '../../services/api'

export default function AdminPermissions() {
  const toast = useToast()
  const perms = useApi(() => Admin.permissions())
  const people = useApi(() => Promise.all([Admin.patients(), Admin.doctors()]))
  const [patient, setPatient] = useState('')
  const [doctor, setDoctor] = useState('')
  const [busy, setBusy] = useState(null)

  const grant = async (e) => {
    e.preventDefault(); setBusy('grant')
    try { await Admin.grant(patient, doctor); toast.success('Doctor assigned to patient'); setPatient(''); setDoctor(''); perms.reload() }
    catch (err) { toast.error(await errorMessage(err)) } finally { setBusy(null) }
  }
  const revoke = async (p) => {
    setBusy(p.id)
    try { await Admin.revoke(p.id); toast.success('Permission revoked'); perms.reload() } catch (err) { toast.error(await errorMessage(err)) } finally { setBusy(null) }
  }
  const [patients, doctors] = people.data || [[], []]

  return (
    <>
      <PageHeader title="Access permissions" description="Doctors can open a patient's records only while an active permission exists. Patients can also grant and revoke access themselves." />
      <Card title="Assign a doctor" className="mb-6">
        <form onSubmit={grant} className="grid items-end gap-3 sm:grid-cols-[1fr_1fr_auto]">
          <Field label="Patient">
            <select className="input" value={patient} onChange={(e) => setPatient(e.target.value)}>
              <option value="">Select patient…</option>
              {patients.map((p) => <option key={p.patient_id} value={p.patient_id}>{p.pseudonym_id} · {p.full_name}</option>)}
            </select>
          </Field>
          <Field label="Doctor">
            <select className="input" value={doctor} onChange={(e) => setDoctor(e.target.value)}>
              <option value="">Select doctor…</option>
              {doctors.filter((d) => d.is_active).map((d) => <option key={d.doctor_id} value={d.doctor_id}>{d.full_name} · {d.specialization}</option>)}
            </select>
          </Field>
          <Button type="submit" icon={Plus} loading={busy === 'grant'} disabled={!patient || !doctor}>Grant access</Button>
        </form>
      </Card>
      <Card bodyClass="" title="Permissions">
        {perms.loading ? <Loading /> : perms.error ? <div className="p-5"><ErrorState message={perms.error} onRetry={perms.reload} /></div> : (
          <Table rows={perms.data} empty={<EmptyState title="No permissions yet" />} columns={[
            { key: 'p', header: 'Patient', render: (p) => <span className="font-mono text-xs">{p.patient_pseudonym}</span> },
            { key: 'd', header: 'Doctor', render: (p) => p.doctor_name },
            { key: 's', header: 'Status', render: (p) => p.status === 'active' ? <Badge tone="green">Active</Badge> : <Badge tone="slate">Revoked</Badge> },
            { key: 'g', header: 'Granted', render: (p) => <span className="text-xs">{fmtDate(p.granted_at)}</span> },
            { key: 'r', header: 'Revoked', render: (p) => <span className="text-xs">{fmtDate(p.revoked_at)}</span> },
            { key: 'a', header: '', className: 'text-right', render: (p) => p.status === 'active' && (
              <Button size="sm" variant="secondary" icon={ShieldOff} loading={busy === p.id} onClick={() => revoke(p)}>Revoke</Button>) },
          ]} />
        )}
      </Card>
    </>
  )
}
