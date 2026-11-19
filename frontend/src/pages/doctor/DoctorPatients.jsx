import { ChevronRight, Search, Stethoscope } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Card, EmptyState, ErrorState, Loading, PageHeader, Table, fmtDate } from '../../components/ui'
import { useApi } from '../../hooks/useApi'
import { Doctor } from '../../services/api'

export default function DoctorPatients() {
  const navigate = useNavigate()
  const { data, loading, error, reload } = useApi(() => Doctor.patients())
  const [q, setQ] = useState('')
  const rows = (data || []).filter((p) => `${p.full_name} ${p.pseudonym_id}`.toLowerCase().includes(q.toLowerCase()))
  return (
    <>
      <PageHeader title="Patient records" description="Patients who have granted you access. Access is checked on the server for every request and can be revoked by the patient at any time." />
      <Card bodyClass="" title={`${data?.length ?? 0} authorized patients`} action={
        <div className="relative"><Search className="pointer-events-none absolute top-2.5 left-2.5 h-4 w-4 text-slate-400" />
          <input className="input w-56 pl-8" placeholder="Search name or ID" value={q} onChange={(e) => setQ(e.target.value)} /></div>}>
        {loading ? <Loading /> : error ? <div className="p-5"><ErrorState message={error} onRetry={reload} /></div> : (
          <Table rows={rows} rowKey={(p) => p.patient_id} onRowClick={(p) => navigate(`/doctor/patients/${p.patient_id}`)}
            empty={<EmptyState icon={Stethoscope} title="No authorized patients" description="Patients grant access from their profile, or an administrator can assign them." />}
            columns={[
              { key: 'n', header: 'Patient', render: (p) => <div><p className="font-medium text-slate-900">{p.full_name}</p><p className="font-mono text-xs text-slate-500">{p.pseudonym_id}</p></div> },
              { key: 's', header: 'Sex', render: (p) => <span className="capitalize">{p.sex || '–'}</span> },
              { key: 'c', header: 'Scans', render: (p) => <span className="tabular-nums">{p.scans}</span> },
              { key: 'l', header: 'Last scan', render: (p) => fmtDate(p.last_scan_at) },
              { key: 'g', header: 'Access since', render: (p) => fmtDate(p.granted_at) },
              { key: 'go', header: '', className: 'w-8', render: () => <ChevronRight className="h-4 w-4 text-slate-400" /> },
            ]} />
        )}
      </Card>
    </>
  )
}
