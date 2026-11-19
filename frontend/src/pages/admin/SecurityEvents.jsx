import { AlertOctagon, AlertTriangle, CheckCircle2, Info, ShieldAlert } from 'lucide-react'
import { useState } from 'react'
import { Badge, Button, Card, EmptyState, ErrorState, Loading, PageHeader, Table, fmtDate } from '../../components/ui'
import { useApi } from '../../hooks/useApi'
import { useToast } from '../../hooks/useToast'
import { Admin, errorMessage } from '../../services/api'

const SEVERITY = {
  low: { tone: 'slate', icon: Info }, medium: { tone: 'blue', icon: Info },
  high: { tone: 'amber', icon: AlertTriangle }, critical: { tone: 'red', icon: AlertOctagon },
}

export default function SecurityEvents() {
  const toast = useToast()
  const [filter, setFilter] = useState('open')
  const { data, loading, error, reload } = useApi(() => Admin.events({ resolved: filter === 'all' ? undefined : filter === 'resolved' }), [filter])
  const [busy, setBusy] = useState(null)
  const resolve = async (ev) => {
    setBusy(ev.id)
    try { await Admin.resolve(ev.id); toast.success('Event marked as resolved'); reload() } catch (e) { toast.error(await errorMessage(e)) } finally { setBusy(null) }
  }
  return (
    <>
      <PageHeader title="Security events" description="Brute-force lockouts, unauthorized access attempts, integrity failures and signature verification failures." />
      <div className="mb-4 inline-flex rounded-lg bg-slate-100 p-0.5">
        {['open', 'resolved', 'all'].map((f) => (
          <button key={f} onClick={() => setFilter(f)} className={`rounded-md px-3 py-1.5 text-xs font-medium capitalize ${filter === f ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500'}`}>{f}</button>
        ))}
      </div>
      <Card bodyClass="">
        {loading ? <Loading /> : error ? <div className="p-5"><ErrorState message={error} onRetry={reload} /></div> : (
          <Table rows={data} empty={<EmptyState icon={ShieldAlert} title="No security events" description="Nothing needs attention." />} columns={[
            { key: 's', header: 'Severity', render: (e) => { const s = SEVERITY[e.severity] || SEVERITY.low; return <Badge tone={s.tone} icon={s.icon}>{e.severity}</Badge> } },
            { key: 't', header: 'Event', render: (e) => <div><p className="font-mono text-xs font-medium">{e.event_type}</p><p className="mt-0.5 text-xs text-slate-600">{e.description}</p></div> },
            { key: 'u', header: 'User / IP', render: (e) => <div className="font-mono text-xs"><p>{e.user_id ? e.user_id.slice(0, 8) : '–'}</p><p className="text-slate-400">{e.ip_address || '–'}</p></div> },
            { key: 'c', header: 'Time', render: (e) => <span className="text-xs whitespace-nowrap">{fmtDate(e.created_at)}</span> },
            { key: 'a', header: '', className: 'text-right', render: (e) => e.resolved ? <Badge tone="green" icon={CheckCircle2}>Resolved</Badge> :
              <Button size="sm" variant="secondary" loading={busy === e.id} onClick={() => resolve(e)}>Resolve</Button> },
          ]} />
        )}
      </Card>
    </>
  )
}
