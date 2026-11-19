import { Link2, ShieldCheck, ShieldX } from 'lucide-react'
import { useState } from 'react'
import { Alert, Badge, Button, Card, ErrorState, Loading, PageHeader, Table, fmtDate, shortHash } from '../../components/ui'
import { useApi } from '../../hooks/useApi'
import { useToast } from '../../hooks/useToast'
import { Security, errorMessage } from '../../services/api'

const EVENTS = ['LOGIN_SUCCESS', 'LOGIN_FAILURE', 'ACCOUNT_LOCKED', 'LOGOUT', 'REGISTER', 'XRAY_UPLOAD', 'IMAGE_ACCESS', 'IMAGE_DECRYPTION',
  'INTEGRITY_CHECK', 'AI_PREDICTION', 'REPORT_GENERATION', 'REPORT_DOWNLOAD', 'SIGNATURE_VERIFICATION', 'UNAUTHORIZED_ACCESS',
  'PERMISSION_GRANT', 'PERMISSION_REVOKE', 'DOCTOR_COMMENT', 'ADMIN_ACTION', 'PASSWORD_CHANGE', 'PASSWORD_RESET', 'AUDIT_CHAIN_VERIFY']
const RESULT_TONE = { success: 'green', failure: 'red', denied: 'amber' }

export default function AuditLogs() {
  const toast = useToast()
  const [eventType, setEventType] = useState('')
  const [result, setResult] = useState('')
  const [page, setPage] = useState(1)
  const { data, loading, error, reload } = useApi(
    () => Security.auditLogs({ event_type: eventType || undefined, result: result || undefined, page, page_size: 50 }), [eventType, result, page])
  const [chain, setChain] = useState(null)
  const [checking, setChecking] = useState(false)

  const verify = async () => {
    setChecking(true)
    try { setChain(await Security.verifyChain()); reload() } catch (e) { toast.error(await errorMessage(e)) } finally { setChecking(false) }
  }
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1

  return (
    <>
      <PageHeader title="Audit logs"
        description="An append-only, hash-chained trail. Each entry stores SHA-256(previous hash ‖ entry), so altering or deleting any past entry breaks the chain. PostgreSQL triggers also reject UPDATE and DELETE. Entries hold identifiers only, never medical content."
        actions={<Button icon={Link2} loading={checking} onClick={verify}>Verify hash chain</Button>} />
      {chain && (
        <div className="mb-5">
          {chain.intact
            ? <Alert tone="green" icon={ShieldCheck} title="Audit chain intact">{chain.entries_checked} entries verified. Head hash <span className="font-mono">{shortHash(chain.head_hash, 16)}</span></Alert>
            : <Alert tone="red" icon={ShieldX} title="Audit chain BROKEN">Tampering detected at entry #{chain.broken_at_seq}: {chain.reason}</Alert>}
        </div>
      )}
      <Card bodyClass="" title={data ? `${data.total} entries` : 'Entries'} action={
        <div className="flex gap-2">
          <select className="input w-52" value={eventType} onChange={(e) => { setEventType(e.target.value); setPage(1) }}>
            <option value="">All event types</option>{EVENTS.map((e) => <option key={e} value={e}>{e}</option>)}
          </select>
          <select className="input w-32" value={result} onChange={(e) => { setResult(e.target.value); setPage(1) }}>
            <option value="">All results</option><option value="success">success</option><option value="failure">failure</option><option value="denied">denied</option>
          </select>
        </div>}>
        {loading ? <Loading /> : error ? <div className="p-5"><ErrorState message={error} onRetry={reload} /></div> : (
          <>
            <Table rows={data.items} rowKey={(r) => r.seq} columns={[
              { key: 'seq', header: '#', render: (r) => <span className="tabular-nums text-slate-500">{r.seq}</span> },
              { key: 't', header: 'Time', render: (r) => <span className="text-xs whitespace-nowrap">{fmtDate(r.created_at)}</span> },
              { key: 'e', header: 'Event', render: (r) => <div><p className="font-mono text-xs font-medium text-slate-800">{r.event_type}</p><p className="font-mono text-[11px] text-slate-400">{r.event_id.slice(0, 8)}</p></div> },
              { key: 'r', header: 'Result', render: (r) => <Badge tone={RESULT_TONE[r.result] || 'slate'}>{r.result}</Badge> },
              { key: 'u', header: 'User', render: (r) => r.user_id ? <div><p className="font-mono text-xs">{r.user_id.slice(0, 8)}</p><p className="text-[11px] text-slate-400">{r.user_role}</p></div> : <span className="text-xs text-slate-400">anonymous</span> },
              { key: 'rec', header: 'Record', render: (r) => r.record_id ? <span className="font-mono text-xs">{r.record_type}:{r.record_id.slice(0, 8)}</span> : '–' },
              { key: 'ip', header: 'IP', render: (r) => <span className="font-mono text-xs">{r.ip_address || '–'}</span> },
              { key: 'h', header: 'Entry hash', render: (r) => <span className="font-mono text-[11px] text-slate-500" title={r.entry_hash}>{r.entry_hash.slice(0, 12)}…</span> },
            ]} />
            <div className="flex items-center justify-between border-t border-slate-100 px-4 py-3 text-sm">
              <span className="text-slate-500">Page {page} of {pages}</span>
              <div className="flex gap-2">
                <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
                <Button size="sm" variant="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
              </div>
            </div>
          </>
        )}
      </Card>
    </>
  )
}
