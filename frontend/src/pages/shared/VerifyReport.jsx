import { FileSearch, FileUp, ShieldCheck } from 'lucide-react'
import { useRef, useState } from 'react'
import { VerificationResult } from '../../components/reports'
import { Alert, Button, Card, Field, Loading, PageHeader, fmtDate } from '../../components/ui'
import { useApi } from '../../hooks/useApi'
import { useAuth } from '../../hooks/useAuth'
import { Doctor, Patient, Reports, errorMessage } from '../../services/api'

export default function VerifyReport() {
  const { user } = useAuth()
  const input = useRef(null)
  const [file, setFile] = useState(null)
  const [reportNumber, setReportNumber] = useState('')
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [selected, setSelected] = useState('')
  const list = useApi(() => (user.role === 'patient' ? Patient.reports() : user.role === 'doctor' ? Doctor.reports() : Promise.resolve([])))

  const run = async (fn) => {
    setBusy(true); setError(null); setResult(null)
    try { setResult(await fn()) } catch (e) { setError(await errorMessage(e, 'Verification failed')) } finally { setBusy(false) }
  }

  return (
    <>
      <PageHeader title="Verify a report" description="Confirm that a MedSecure report is authentic and has not been modified since it was signed. Verification recomputes the SHA-256 digest of the file and checks the RSA-PSS signature against the signing public key." />
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="space-y-6">
          <Card title="Upload a PDF" subtitle="The report ID is read from the file's metadata">
            <div onClick={() => input.current?.click()} role="button" tabIndex={0}
              onKeyDown={(e) => e.key === 'Enter' && input.current?.click()}
              onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); setFile(e.dataTransfer.files[0]) }}
              className="flex cursor-pointer flex-col items-center rounded-xl border-2 border-dashed border-slate-300 px-6 py-10 text-center hover:border-navy-300 hover:bg-slate-50">
              <FileUp className="mb-2 h-6 w-6 text-navy-600" />
              <p className="text-sm font-medium text-slate-800">{file ? file.name : 'Drop a report PDF here or click to browse'}</p>
              <p className="mt-1 text-xs text-slate-500">The file is hashed on the server and never stored</p>
            </div>
            <input ref={input} type="file" accept="application/pdf" className="hidden" onChange={(e) => setFile(e.target.files[0])} />
            <div className="mt-4">
              <Field label="Report number (optional)" hint="Only needed if the file was altered so badly that its ID can't be read">
                <input className="input" placeholder="MSR-20261105-ABC123" value={reportNumber} onChange={(e) => setReportNumber(e.target.value)} />
              </Field>
            </div>
            <Button className="mt-4 w-full" icon={ShieldCheck} loading={busy} disabled={!file} onClick={() => run(() => Reports.verifyUpload(file, reportNumber.trim()))}>Verify uploaded file</Button>
          </Card>

          {user.role !== 'admin' && (
            <Card title="Or verify a stored report" subtitle="Decrypts the stored copy and checks its signature">
              {list.loading ? <Loading /> : list.data?.length ? (
                <div className="flex gap-2">
                  <select className="input" value={selected} onChange={(e) => setSelected(e.target.value)}>
                    <option value="">Select a report…</option>
                    {list.data.map((r) => <option key={r.id} value={r.id}>{r.report_number} · {r.patient_pseudonym} · {fmtDate(r.created_at)}</option>)}
                  </select>
                  <Button variant="secondary" icon={FileSearch} disabled={!selected || busy} onClick={() => run(() => Reports.verifyStored(selected))}>Verify</Button>
                </div>
              ) : <p className="text-sm text-slate-500">No reports available.</p>}
            </Card>
          )}
        </div>
        <Card title="Result">
          {busy ? <Loading label="Verifying signature…" /> : error ? <Alert tone="red">{error}</Alert> : result ? <VerificationResult result={result} /> : (
            <p className="text-sm text-slate-500">Upload a report or choose a stored one to see the verification result. If even a single byte of the PDF changed, the signature check fails.</p>
          )}
        </Card>
      </div>
    </>
  )
}
