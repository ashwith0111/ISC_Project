import { BadgeCheck, CheckCircle2, Download, FileSignature, FileText, ShieldCheck, XCircle } from 'lucide-react'
import { useState } from 'react'
import { useToast } from '../hooks/useToast'
import { Reports, errorMessage, saveBlob } from '../services/api'
import { PredictionLabel } from './medical'
import { Alert, Badge, Button, EmptyState, Modal, Table, fmtDate, shortHash } from './ui'

export function useReportActions() {
  const toast = useToast()
  const [busy, setBusy] = useState(null)
  const [result, setResult] = useState(null)

  const run = async (key, fn) => {
    setBusy(key)
    try { await fn() } catch (e) { toast.error(await errorMessage(e)) } finally { setBusy(null) }
  }
  return {
    busy, result, setResult,
    download: (r) => run(`dl-${r.id}`, async () => {
      saveBlob(await Reports.download(r.id), `${r.report_number}.pdf`)
      toast.success('Signature verified before download. Report saved.')
    }),
    signature: (r) => run(`sig-${r.id}`, async () => saveBlob(await Reports.signature(r.id), `${r.report_number}.sig.json`)),
    verify: (r) => run(`v-${r.id}`, async () => setResult(await Reports.verifyStored(r.id))),
  }
}

export function ReportsTable({ reports, showPatient, canDownload = true }) {
  const a = useReportActions()
  if (!reports?.length) {
    return <EmptyState icon={FileText} title="No reports yet" description="Signed reports appear here after an analysis is completed and a report is generated." />
  }
  return (
    <>
      <Table
        rows={reports}
        columns={[
          { key: 'report_number', header: 'Report', render: (r) => (
            <div>
              <p className="font-medium text-slate-900">{r.report_number}</p>
              <p className="text-xs text-slate-500">{fmtDate(r.created_at)}</p>
            </div>) },
          ...(showPatient ? [{ key: 'patient', header: 'Patient', render: (r) => <span className="font-mono text-xs">{r.patient_pseudonym}</span> }] : []),
          { key: 'label', header: 'Result', render: (r) => (
            <div className="flex flex-wrap items-center gap-1.5">
              {r.label && <PredictionLabel label={r.label} />}
              {r.confidence != null && <span className="text-xs tabular-nums text-slate-500">{Math.round(r.confidence * 100)}%</span>}
              {r.is_demo && <Badge tone="red">DEMO</Badge>}
            </div>) },
          { key: 'sig', header: 'Signature', render: (r) => (
            <div>
              <Badge tone="teal" icon={FileSignature}>RSA-PSS</Badge>
              <p className="mt-1 font-mono text-[11px] text-slate-400">{shortHash(r.pdf_sha256, 10)}</p>
            </div>) },
          { key: 'actions', header: '', className: 'text-right', render: (r) => (
            <div className="flex justify-end gap-1.5">
              <Button size="sm" variant="secondary" icon={ShieldCheck} loading={a.busy === `v-${r.id}`} onClick={() => a.verify(r)}>Verify</Button>
              {canDownload && <Button size="sm" variant="secondary" icon={Download} loading={a.busy === `dl-${r.id}`} onClick={() => a.download(r)}>PDF</Button>}
              <Button size="sm" variant="ghost" loading={a.busy === `sig-${r.id}`} onClick={() => a.signature(r)} title="Download detached signature">.sig</Button>
            </div>) },
        ]}
      />
      <Modal open={!!a.result} onClose={() => a.setResult(null)} title="Signature verification">
        <VerificationResult result={a.result} />
      </Modal>
    </>
  )
}

export function VerificationResult({ result }) {
  if (!result) return null
  const rows = [
    ['Signature (RSA-PSS)', result.signature_valid],
    ['Report integrity (SHA-256)', result.integrity_valid],
    ['Trusted signing key', result.trusted_signer],
  ]
  return (
    <div className="space-y-4">
      <Alert tone={result.valid ? 'green' : 'red'} icon={result.valid ? BadgeCheck : XCircle}
        title={result.valid ? 'Report authentic and unmodified' : 'Verification failed'}>
        {result.message}
      </Alert>
      <ul className="divide-y divide-slate-100 rounded-lg border border-slate-100">
        {rows.map(([label, ok]) => (
          <li key={label} className="flex items-center justify-between px-3 py-2.5 text-sm">
            <span className="text-slate-700">{label}</span>
            {ok ? <span className="flex items-center gap-1 text-emerald-700"><CheckCircle2 className="h-4 w-4" />Valid</span>
              : <span className="flex items-center gap-1 text-red-700"><XCircle className="h-4 w-4" />Invalid</span>}
          </li>
        ))}
      </ul>
      <dl className="grid gap-3 text-xs sm:grid-cols-2">
        <div><dt className="text-slate-500">Report</dt><dd className="font-medium text-slate-800">{result.report_number}</dd></div>
        <div><dt className="text-slate-500">Signed at</dt><dd className="font-medium text-slate-800">{fmtDate(result.signed_at)}</dd></div>
        <div><dt className="text-slate-500">Signer</dt><dd className="font-medium text-slate-800">{result.signer_identity}</dd></div>
        <div><dt className="text-slate-500">Algorithm</dt><dd className="font-medium text-slate-800">{result.algorithm}</dd></div>
        <div className="sm:col-span-2"><dt className="text-slate-500">Signing key fingerprint (SHA-256)</dt><dd className="mono text-slate-700">{result.signing_key_id}</dd></div>
        <div className="sm:col-span-2"><dt className="text-slate-500">Signed digest</dt><dd className="mono text-slate-700">{result.signed_sha256}</dd></div>
        {result.computed_sha256 && (
          <div className="sm:col-span-2"><dt className="text-slate-500">Digest of {result.source === 'uploaded_file' ? 'uploaded file' : 'stored copy'}</dt>
            <dd className={`mono ${result.integrity_valid ? 'text-slate-700' : 'text-red-700'}`}>{result.computed_sha256}</dd></div>
        )}
      </dl>
      {result.is_demo && <p className="text-xs text-red-700">This report was generated in DEMO MODE. The signature is real; the prediction is a placeholder.</p>}
    </div>
  )
}
