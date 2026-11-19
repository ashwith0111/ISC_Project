import { ArrowLeft, Brain, Download, FileSignature, Fingerprint, MessageSquare, RefreshCw, Workflow } from 'lucide-react'
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { CryptoWorkflow } from '../../components/crypto'
import { ImageViewer, IntegritySteps, PredictionCard } from '../../components/medical'
import { Alert, Badge, Button, Card, EmptyState, ErrorState, Loading, Modal, PageHeader, fmtBytes, fmtDate } from '../../components/ui'
import { useApi } from '../../hooks/useApi'
import { useAuth } from '../../hooks/useAuth'
import { useToast } from '../../hooks/useToast'
import { Reports, Xray, errorMessage, saveBlob } from '../../services/api'

function Comments({ xrayId, canWrite }) {
  const toast = useToast()
  const { data, loading, error, reload } = useApi(() => Xray.comments(xrayId), [xrayId])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    try { await Xray.addComment(xrayId, text.trim()); setText(''); reload(); toast.success('Comment added') }
    catch (err) { toast.error(await errorMessage(err)) } finally { setBusy(false) }
  }
  return (
    <Card title="Clinician comments" subtitle={canWrite ? 'Visible to the patient and to authorized clinicians' : 'Added by your authorized doctors'}>
      {loading ? <Loading /> : error ? <ErrorState message={error} onRetry={reload} /> : data.length === 0 ? (
        <p className="text-sm text-slate-500">No comments yet.</p>
      ) : (
        <ul className="space-y-3">
          {data.map((c) => (
            <li key={c.id} className="rounded-lg bg-slate-50 px-3.5 py-2.5">
              <p className="text-xs text-slate-500"><span className="font-medium text-slate-700">{c.doctor_name}</span> · {fmtDate(c.created_at)}</p>
              <p className="mt-1 text-sm whitespace-pre-wrap text-slate-800">{c.comment}</p>
            </li>
          ))}
        </ul>
      )}
      {canWrite && (
        <form onSubmit={submit} className="mt-4 space-y-2">
          <textarea className="input min-h-20" placeholder="Add a clinical review note…" value={text} onChange={(e) => setText(e.target.value)} maxLength={2000} />
          <div className="flex justify-end"><Button type="submit" size="sm" icon={MessageSquare} loading={busy} disabled={text.trim().length < 2}>Add comment</Button></div>
        </form>
      )}
    </Card>
  )
}

export default function ScanDetail() {
  const { id } = useParams()
  const { user } = useAuth()
  const toast = useToast()
  const navigate = useNavigate()
  const { data: scan, loading, error, reload } = useApi(() => Xray.get(id), [id])
  const [busy, setBusy] = useState(null)
  const [integrity, setIntegrity] = useState(null)
  const [showWorkflow, setShowWorkflow] = useState(false)
  const [actionError, setActionError] = useState(null)

  const act = async (key, fn) => {
    setBusy(key)
    setActionError(null)
    try { await fn() } catch (err) {
      const msg = await errorMessage(err)
      setActionError(msg)
      toast.error(msg)
      if (err.response?.data?.integrity) setIntegrity(err.response.data.integrity)
    } finally { setBusy(null) }
  }

  if (loading) return <Loading />
  if (error) return <ErrorState message={error} onRetry={reload} />
  const pred = scan.latest_prediction

  return (
    <>
      <button onClick={() => navigate(-1)} className="mb-3 flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="h-4 w-4" /> Back</button>
      <PageHeader
        title={`Scan ${scan.file_label}`}
        description={`Patient ${scan.patient_pseudonym} · uploaded ${fmtDate(scan.created_at)} · ${scan.width}×${scan.height}px · ${fmtBytes(scan.original_size)}`}
        actions={<>
          <Button variant="secondary" icon={Fingerprint} loading={busy === 'int'} onClick={() => act('int', async () => setIntegrity(await Xray.integrity(id)))}>Verify integrity</Button>
          <Button variant="secondary" icon={Workflow} onClick={() => setShowWorkflow(true)}>Crypto workflow</Button>
        </>}
      />
      {actionError && <div className="mb-4"><Alert tone="red">{actionError}</Alert></div>}

      <div className="grid gap-6 lg:grid-cols-5">
        <Card className="lg:col-span-3" title="Image">
          <ImageViewer key={pred?.id || 'none'} xrayId={scan.id} predictionId={pred?.id} isDemo={pred?.is_demo} />
        </Card>
        <div className="space-y-6 lg:col-span-2">
          <Card title="AI analysis" action={pred && <Button size="sm" variant="ghost" icon={RefreshCw} loading={busy === 'an'} onClick={() => act('an', async () => { await Xray.analyze(id); await reload(); toast.success('Re-analysis complete') })}>Re-run</Button>}>
            {pred ? <PredictionCard prediction={pred} /> : (
              <EmptyState icon={Brain} title="Not analysed yet" description="The image is decrypted in memory only after its integrity has been verified."
                action={<Button variant="teal" icon={Brain} loading={busy === 'an'} onClick={() => act('an', async () => { await Xray.analyze(id); await reload(); toast.success('Analysis complete') })}>Run AI analysis</Button>} />
            )}
          </Card>
          {pred && (
            <Card title="Signed report">
              {scan.report_id ? (
                <div className="space-y-3">
                  <Badge tone="teal" icon={FileSignature}>Signed with RSA-PSS · SHA-256</Badge>
                  <Button className="w-full" icon={Download} loading={busy === 'dl'} onClick={() => act('dl', async () => {
                    const r = await Reports.get(scan.report_id)
                    saveBlob(await Reports.download(scan.report_id), `${r.report_number}.pdf`)
                    toast.success('Signature verified. Report downloaded.')
                  })}>Download signed PDF</Button>
                  <Button variant="ghost" size="sm" className="w-full" loading={busy === 'gen'} onClick={() => act('gen', async () => { await Reports.generate(pred.id); await reload(); toast.success('New signed report generated') })}>Generate a new version</Button>
                </div>
              ) : (
                <div className="space-y-3">
                  <p className="text-sm text-slate-600">Generate a PDF report. It is hashed with SHA-256, signed with the system's RSA-PSS key, and stored encrypted.</p>
                  <Button className="w-full" icon={FileSignature} loading={busy === 'gen'} onClick={() => act('gen', async () => { await Reports.generate(pred.id); await reload(); toast.success('Report generated and digitally signed') })}>Generate signed report</Button>
                </div>
              )}
            </Card>
          )}
        </div>
      </div>

      <div className="mt-6"><Comments xrayId={scan.id} canWrite={user.role === 'doctor'} /></div>

      <Modal open={!!integrity} onClose={() => setIntegrity(null)} title="Integrity verification">
        <IntegritySteps result={integrity} />
      </Modal>
      <Modal open={showWorkflow} onClose={() => setShowWorkflow(false)} title={`Cryptographic workflow · ${scan.file_label}`} wide>
        {showWorkflow && <CryptoWorkflow xrayId={scan.id} />}
      </Modal>
    </>
  )
}
