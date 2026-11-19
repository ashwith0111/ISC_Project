import { ChevronRight, Lock, ScanLine } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { PredictionLabel } from './medical'
import { Badge, EmptyState, StatusPill, Table, fmtDate } from './ui'

export function ScanStatus({ scan }) {
  const p = scan.latest_prediction
  if (!p) return <Badge tone="slate">Awaiting analysis</Badge>
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <PredictionLabel label={p.label} />
      <span className="text-xs tabular-nums text-slate-500">{Math.round(p.confidence * 100)}%</span>
      {p.is_uncertain && <Badge tone="amber">Review advised</Badge>}
      {p.is_demo && <Badge tone="red">DEMO</Badge>}
    </div>
  )
}

export function ScansTable({ scans, showPatient, emptyAction }) {
  const navigate = useNavigate()
  if (!scans?.length) {
    return <EmptyState icon={ScanLine} title="No scans yet" description="Uploaded chest X-rays are encrypted and listed here." action={emptyAction} />
  }
  return (
    <Table
      rows={scans}
      onRowClick={(s) => navigate(`/scans/${s.id}`)}
      columns={[
        { key: 'file', header: 'File ID', render: (s) => (
          <div><p className="font-medium text-slate-900">{s.file_label}</p><p className="text-xs text-slate-500">{fmtDate(s.created_at)}</p></div>) },
        ...(showPatient ? [{ key: 'patient', header: 'Patient', render: (s) => <span className="font-mono text-xs">{s.patient_pseudonym}</span> }] : []),
        { key: 'enc', header: 'Protection', render: (s) => <Badge tone="teal" icon={Lock}>{s.encryption?.algorithm}</Badge> },
        { key: 'int', header: 'Integrity', render: (s) => <StatusPill ok={s.encryption?.last_verification_ok} okText="Verified" pendingText="Not yet checked" /> },
        { key: 'result', header: 'AI result', render: (s) => <ScanStatus scan={s} /> },
        { key: 'go', header: '', className: 'w-8', render: () => <ChevronRight className="h-4 w-4 text-slate-400" /> },
      ]}
    />
  )
}
