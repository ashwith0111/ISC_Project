import { CheckCircle2, FileSignature, Fingerprint, Globe, KeyRound, Lock, RefreshCw, ShieldCheck, UserCog, Workflow, XCircle } from 'lucide-react'
import { useState } from 'react'
import { CryptoWorkflow } from '../../components/crypto'
import { IntegritySteps } from '../../components/medical'
import { Alert, Badge, Button, Card, EmptyState, ErrorState, Loading, Modal, PageHeader, StatusPill, Table, fmtBytes, fmtDate, shortHash } from '../../components/ui'
import { useApi } from '../../hooks/useApi'
import { useAuth } from '../../hooks/useAuth'
import { useToast } from '../../hooks/useToast'
import { Security, Xray, errorMessage } from '../../services/api'

const ICONS = { aes: Lock, rsa_oaep: KeyRound, sha256: Fingerprint, jwt: ShieldCheck, rbac: UserCog, tls: Globe, signature: FileSignature }

function ParamList({ params }) {
  const entries = Object.entries(params || {}).filter(([k]) => k !== 'permissions')
  if (!entries.length && !params?.permissions) return null
  return (
    <dl className="mt-3 space-y-1 text-xs">
      {entries.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-3">
          <dt className="text-slate-500">{k.replace(/_/g, ' ')}</dt>
          <dd className={`text-right font-medium text-slate-700 ${String(v).length > 24 ? 'font-mono' : ''}`}>
            {typeof v === 'boolean' ? (v ? 'yes' : 'no') : String(v).length > 40 ? shortHash(String(v), 16) : String(v)}
          </dd>
        </div>
      ))}
      {params?.permissions && (
        <ul className="mt-2 list-disc space-y-0.5 pl-4 text-slate-600">{params.permissions.map((p) => <li key={p}>{p}</li>)}</ul>
      )}
    </dl>
  )
}

export default function SecurityCentre() {
  const { user } = useAuth()
  const toast = useToast()
  const status = useApi(() => Security.status())
  const files = useApi(() => Security.files())
  const [workflow, setWorkflow] = useState(null)
  const [integrity, setIntegrity] = useState(null)
  const [checking, setChecking] = useState(null)

  const verify = async (f) => {
    setChecking(f.xray_id)
    try { setIntegrity(await Xray.integrity(f.xray_id)); files.reload() } catch (e) { toast.error(await errorMessage(e)) } finally { setChecking(null) }
  }

  return (
    <>
      <PageHeader title="Security Centre"
        description="Live status of every security control. Each cryptographic check runs a real self-test against the active keys on every refresh."
        actions={<Button variant="secondary" icon={RefreshCw} loading={status.loading} onClick={() => { status.reload(); files.reload() }}>Re-run checks</Button>} />

      {status.loading && !status.data ? <Loading label="Running cryptographic self-tests…" /> : status.error ? <ErrorState message={status.error} onRetry={status.reload} /> : (
        <>
          <div className="mb-5">
            <Alert tone={status.data.overall_ok ? 'green' : 'amber'} icon={status.data.overall_ok ? CheckCircle2 : XCircle}
              title={status.data.overall_ok ? 'All security controls operational' : 'One or more controls need attention'}>
              Last checked {fmtDate(status.data.checked_at)}.
            </Alert>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {status.data.controls.map((c) => {
              const Icon = ICONS[c.key] || ShieldCheck
              return (
                <div key={c.key} className="card p-4">
                  <div className="flex items-start justify-between gap-2">
                    <div className={`rounded-lg p-2 ${c.ok ? 'bg-teal-50 text-teal-700' : 'bg-red-50 text-red-700'}`}><Icon className="h-4 w-4" /></div>
                    <StatusPill ok={c.ok} okText="Active" failText="Issue" />
                  </div>
                  <p className="mt-3 text-sm font-semibold text-slate-900">{c.name}</p>
                  <p className="mt-0.5 text-xs text-slate-500">{c.detail}</p>
                  <ParamList params={c.params} />
                </div>
              )
            })}
          </div>
        </>
      )}

      <Card className="mt-6" bodyClass="" title="Encrypted files" subtitle={user.role === 'admin' ? 'Metadata only. Administrators cannot decrypt medical images.' : 'Every image you can access, with its protection status'}>
        {files.loading ? <Loading /> : files.error ? <div className="p-5"><ErrorState message={files.error} onRetry={files.reload} /></div> : (
          <Table rows={files.data} rowKey={(r) => r.xray_id}
            empty={<EmptyState icon={Lock} title="No encrypted files" description="Uploaded X-rays and their encryption metadata appear here." />}
            columns={[
              { key: 'file', header: 'File ID', render: (f) => <div><p className="font-medium text-slate-900">{f.file_id}</p><p className="font-mono text-xs text-slate-500">{f.patient_pseudonym}</p></div> },
              { key: 'alg', header: 'Encryption', render: (f) => <div><Badge tone="teal" icon={Lock}>{f.algorithm}</Badge><p className="mt-1 text-xs text-slate-500">{fmtBytes(f.ciphertext_size)} ciphertext</p></div> },
              { key: 'at', header: 'Encrypted', render: (f) => <span className="text-xs">{fmtDate(f.encrypted_at)}</span> },
              { key: 'key', header: 'Key protection', render: (f) => <div><StatusPill ok={f.key_protected} okText="RSA-OAEP wrapped" failText="Unprotected" /><p className="mt-1 font-mono text-[11px] text-slate-400">{f.wrapping_key_id}…</p></div> },
              { key: 'int', header: 'Integrity', render: (f) => <div><StatusPill ok={f.integrity_ok} okText="Verified" pendingText="Not checked" />{f.last_verified_at && <p className="mt-1 text-[11px] text-slate-400">{fmtDate(f.last_verified_at)}</p>}</div> },
              { key: 'a', header: '', className: 'text-right', render: (f) => (
                <div className="flex justify-end gap-1.5">
                  <Button size="sm" variant="secondary" icon={Fingerprint} loading={checking === f.xray_id} onClick={() => verify(f)}>Verify</Button>
                  <Button size="sm" variant="ghost" icon={Workflow} onClick={() => setWorkflow(f)}>Inspect</Button>
                </div>) },
            ]} />
        )}
      </Card>

      <Modal open={!!workflow} onClose={() => setWorkflow(null)} title={`Cryptographic workflow · ${workflow?.file_id}`} wide>
        {workflow && <CryptoWorkflow xrayId={workflow.xray_id} />}
      </Modal>
      <Modal open={!!integrity} onClose={() => setIntegrity(null)} title="Integrity verification"><IntegritySteps result={integrity} /></Modal>
    </>
  )
}
