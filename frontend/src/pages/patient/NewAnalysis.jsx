import { AlertTriangle, ArrowRight, Brain, CheckCircle2, FileUp, Fingerprint, ImageIcon, KeyRound, Lock, Upload, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Alert, Badge, Button, Card, PageHeader, fmtBytes } from '../../components/ui'
import { Disclaimer } from '../../components/medical'
import { useToast } from '../../hooks/useToast'
import { Xray, errorMessage, sha256Hex } from '../../services/api'

const MAX_MB = 10
const TYPES = ['image/png', 'image/jpeg']

async function localChecks(file) {
  const errors = []
  if (!TYPES.includes(file.type)) errors.push('Only PNG and JPEG images are accepted.')
  if (file.size > MAX_MB * 1024 * 1024) errors.push(`File is larger than ${MAX_MB} MB.`)
  if (file.size === 0) errors.push('File is empty.')
  let dims = null
  if (!errors.length) {
    dims = await new Promise((resolve) => {
      const img = new Image()
      img.onload = () => { resolve({ w: img.naturalWidth, h: img.naturalHeight }); URL.revokeObjectURL(img.src) }
      img.onerror = () => resolve(null)
      img.src = URL.createObjectURL(file)
    })
    if (!dims) errors.push('The image could not be decoded.')
    else if (dims.w < 224 || dims.h < 224) errors.push(`Resolution ${dims.w}×${dims.h} is below the 224×224 minimum.`)
  }
  return { errors, dims }
}

export default function NewAnalysis() {
  const toast = useToast()
  const navigate = useNavigate()
  const input = useRef(null)
  const [file, setFile] = useState(null)
  const [preview, setPreview] = useState(null)
  const [check, setCheck] = useState(null)
  const [hash, setHash] = useState(null)
  const [drag, setDrag] = useState(false)
  const [progress, setProgress] = useState(0)
  const [stage, setStage] = useState('idle') // idle | uploading | uploaded | analyzing
  const [record, setRecord] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => () => preview && URL.revokeObjectURL(preview), [preview])

  const choose = async (f) => {
    if (!f) return
    setError(null); setRecord(null); setStage('idle'); setProgress(0); setHash(null)
    setFile(f)
    setPreview(URL.createObjectURL(f))
    const c = await localChecks(f)
    setCheck(c)
    if (!c.errors.length) setHash(await sha256Hex(f))
  }
  const reset = () => { setFile(null); setPreview(null); setCheck(null); setHash(null); setRecord(null); setStage('idle'); setError(null) }

  const upload = async () => {
    setStage('uploading'); setError(null)
    try {
      const rec = await Xray.upload(file, hash, setProgress)
      setRecord(rec); setStage('uploaded')
      toast.success('X-ray encrypted with AES-256-GCM and stored securely.')
    } catch (err) {
      setError(await errorMessage(err, 'Upload failed')); setStage('idle')
    }
  }
  const analyze = async () => {
    setStage('analyzing'); setError(null)
    try {
      await Xray.analyze(record.id)
      toast.success('Analysis complete.')
      navigate(`/scans/${record.id}`)
    } catch (err) {
      setError(await errorMessage(err, 'Analysis failed')); setStage('uploaded')
    }
  }

  const steps = [
    { icon: Fingerprint, label: 'SHA-256 computed in your browser', done: !!hash },
    { icon: Upload, label: 'Sent over TLS, hash re-checked by the server', done: !!record },
    { icon: Lock, label: 'Encrypted with AES-256-GCM (unique key and nonce)', done: !!record },
    { icon: KeyRound, label: 'AES key wrapped with RSA-OAEP; plaintext key discarded', done: !!record },
    { icon: CheckCircle2, label: 'Reference hash signed with RSA-PSS', done: !!record },
  ]

  return (
    <>
      <PageHeader title="New X-ray analysis" description="Upload a chest X-ray (PNG or JPEG, up to 10 MB). It is encrypted before it is stored, and decrypted only inside the analysis service after its integrity is verified." />
      <div className="grid gap-6 lg:grid-cols-5">
        <Card className="lg:col-span-3" title="1. Select image">
          {!file ? (
            <div
              onDragOver={(e) => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
              onDrop={(e) => { e.preventDefault(); setDrag(false); choose(e.dataTransfer.files[0]) }}
              onClick={() => input.current?.click()} role="button" tabIndex={0}
              onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && input.current?.click()}
              className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-16 text-center transition-colors ${drag ? 'border-teal-500 bg-teal-50' : 'border-slate-300 hover:border-navy-300 hover:bg-slate-50'}`}>
              <div className="mb-3 rounded-full bg-navy-50 p-3 text-navy-700"><FileUp className="h-6 w-6" /></div>
              <p className="text-sm font-medium text-slate-800">Drag and drop a chest X-ray, or click to browse</p>
              <p className="mt-1 text-xs text-slate-500">PNG or JPEG · minimum 224×224 px · max {MAX_MB} MB</p>
            </div>
          ) : (
            <div className="grid gap-5 sm:grid-cols-2">
              <div className="relative aspect-square overflow-hidden rounded-lg bg-slate-950">
                <img src={preview} alt="Selected X-ray preview" className="h-full w-full object-contain" />
                {stage === 'idle' && (
                  <button onClick={reset} className="absolute top-2 right-2 rounded-md bg-white/90 p-1 text-slate-600 hover:bg-white" aria-label="Remove image"><X className="h-4 w-4" /></button>
                )}
              </div>
              <div className="space-y-3 text-sm">
                <div className="flex items-center gap-2"><ImageIcon className="h-4 w-4 text-slate-400" /><span className="truncate font-medium text-slate-800">{file.name}</span></div>
                <dl className="grid grid-cols-2 gap-2 text-xs">
                  <div><dt className="text-slate-500">Type</dt><dd className="font-medium">{file.type || 'unknown'}</dd></div>
                  <div><dt className="text-slate-500">Size</dt><dd className="font-medium">{fmtBytes(file.size)}</dd></div>
                  {check?.dims && <div><dt className="text-slate-500">Resolution</dt><dd className="font-medium">{check.dims.w}×{check.dims.h}</dd></div>}
                </dl>
                {check?.errors.length > 0 && <Alert tone="red" title="Image rejected">{check.errors.join(' ')}</Alert>}
                {hash && <div><p className="text-xs text-slate-500">SHA-256 (computed locally)</p><p className="mono text-slate-700">{hash}</p></div>}
                {stage === 'uploading' && (
                  <div>
                    <div className="mb-1 flex justify-between text-xs text-slate-500"><span>Uploading securely…</span><span>{progress}%</span></div>
                    <div className="h-2 overflow-hidden rounded-full bg-slate-100"><div className="h-full bg-teal-600 transition-all" style={{ width: `${progress}%` }} /></div>
                  </div>
                )}
              </div>
            </div>
          )}
          <input ref={input} type="file" accept="image/png,image/jpeg" className="hidden" onChange={(e) => choose(e.target.files[0])} />

          {error && <div className="mt-4"><Alert tone="red">{error}</Alert></div>}
          {record?.quality_warnings?.length > 0 && (
            <div className="mt-4"><Alert tone="amber" icon={AlertTriangle} title="Image quality notes">{record.quality_warnings.join(' ')}</Alert></div>
          )}

          <div className="mt-5 flex flex-wrap justify-end gap-2">
            {stage === 'idle' && <Button icon={Upload} onClick={upload} disabled={!file || !hash || check?.errors.length > 0}>Encrypt & upload</Button>}
            {(stage === 'uploaded' || stage === 'analyzing') && (
              <>
                <Button variant="secondary" onClick={() => navigate(`/scans/${record.id}`)}>View record</Button>
                <Button variant="teal" icon={Brain} loading={stage === 'analyzing'} onClick={analyze}>Run AI analysis <ArrowRight className="h-4 w-4" /></Button>
              </>
            )}
          </div>
        </Card>

        <div className="space-y-6 lg:col-span-2">
          <Card title="2. Secure processing" subtitle="Each step really runs; nothing here is simulated">
            <ol className="space-y-3">
              {steps.map(({ icon: Icon, label, done }) => (
                <li key={label} className="flex items-start gap-3 text-sm">
                  <div className={`rounded-md p-1.5 ${done ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-400'}`}><Icon className="h-4 w-4" /></div>
                  <span className={`pt-0.5 ${done ? 'text-slate-800' : 'text-slate-500'}`}>{label}</span>
                </li>
              ))}
            </ol>
            {record && (
              <div className="mt-5 space-y-2 rounded-lg bg-slate-50 p-3 text-xs">
                <div className="flex items-center justify-between"><span className="text-slate-500">File ID</span><span className="font-medium">{record.file_label}</span></div>
                <div className="flex items-center justify-between"><span className="text-slate-500">Ciphertext</span><span className="font-medium">{fmtBytes(record.encryption.ciphertext_size)}</span></div>
                <div className="flex items-center justify-between"><span className="text-slate-500">Recipient key</span><span className="font-mono">{record.encryption.wrapping_key_id.slice(0, 16)}…</span></div>
                <div className="flex items-center justify-between"><span className="text-slate-500">Status</span><Badge tone="teal" icon={Lock}>Encrypted at rest</Badge></div>
              </div>
            )}
          </Card>
          <Disclaimer />
        </div>
      </div>
    </>
  )
}
