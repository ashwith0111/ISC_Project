import { AlertTriangle, Brain, CheckCircle2, Eye, FlaskConical, Info, Layers, XCircle } from 'lucide-react'
import { useState } from 'react'
import { useSecureImage } from '../hooks/useApi'
import { AI, Xray } from '../services/api'
import { Alert, Badge, Spinner, fmtDate } from './ui'

export function Disclaimer({ compact }) {
  return (
    <p className={`flex gap-2 text-slate-500 ${compact ? 'text-[11px]' : 'text-xs'}`}>
      <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
      AI output is decision support for academic demonstration only. It is not a medical diagnosis and must be
      reviewed by a qualified healthcare professional.
    </p>
  )
}

export function DemoBanner() {
  return (
    <Alert tone="red" icon={FlaskConical} title="DEMO MODE: not a model prediction">
      No trained model is loaded, so this result is a deterministic placeholder that demonstrates the secure
      workflow. Train and promote a model (see README) to get real predictions.
    </Alert>
  )
}

export function PredictionLabel({ label }) {
  return label === 'PNEUMONIA'
    ? <Badge tone="amber">Pneumonia pattern</Badge>
    : <Badge tone="green">Normal</Badge>
}

export function ConfidenceBar({ value }) {
  const pct = Math.round(value * 100)
  return (
    <div>
      <div className="mb-1 flex justify-between text-xs text-slate-500"><span>Confidence</span><span className="tabular-nums font-medium text-slate-700">{pct}%</span></div>
      <div className="h-2 overflow-hidden rounded-full bg-slate-100" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
        <div className="h-full rounded-full bg-navy-600" style={{ width: `${pct}%` }} />
      </div>
    </div>
  )
}

export function PredictionCard({ prediction }) {
  if (!prediction) return null
  const p = prediction
  return (
    <div className="space-y-4">
      {p.is_demo && <DemoBanner />}
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="rounded-lg bg-navy-50 p-2.5 text-navy-700"><Brain className="h-5 w-5" aria-hidden /></div>
          <div>
            <p className="text-xs text-slate-500">Model output</p>
            <p className="text-lg font-semibold text-slate-900">{p.label === 'PNEUMONIA' ? 'Pneumonia' : 'Normal'}</p>
          </div>
        </div>
        <PredictionLabel label={p.label} />
      </div>
      <ConfidenceBar value={p.confidence} />
      <dl className="grid grid-cols-2 gap-3 text-xs">
        <div><dt className="text-slate-500">P(pneumonia)</dt><dd className="font-medium tabular-nums text-slate-800">{p.prob_pneumonia.toFixed(3)}</dd></div>
        <div><dt className="text-slate-500">Model version</dt><dd className="font-medium text-slate-800">{p.model_version}</dd></div>
        <div><dt className="text-slate-500">Analysed</dt><dd className="font-medium text-slate-800">{fmtDate(p.created_at)}</dd></div>
        <div><dt className="text-slate-500">Inference</dt><dd className="font-medium tabular-nums text-slate-800">{p.inference_ms} ms</dd></div>
      </dl>
      {p.is_uncertain && (
        <Alert tone="amber" icon={AlertTriangle} title="Low-confidence result">
          The model is uncertain about this image. Professional review by a radiologist is strongly recommended.
        </Alert>
      )}
      <Disclaimer />
    </div>
  )
}

/** Original X-ray with optional Grad-CAM overlay (heatmap fetched separately and blended client-side). */
export function ImageViewer({ xrayId, predictionId, isDemo }) {
  const [mode, setMode] = useState(predictionId ? 'overlay' : 'original')
  const [opacity, setOpacity] = useState(0.55)
  const img = useSecureImage(() => Xray.image(xrayId), [xrayId])
  const heat = useSecureImage(predictionId ? () => AI.gradcam(predictionId, 'heatmap') : null, [predictionId])

  const modes = [
    { key: 'original', label: 'Original', icon: Eye },
    ...(predictionId ? [{ key: 'overlay', label: 'Grad-CAM', icon: Layers }, { key: 'side', label: 'Side by side', icon: Layers }] : []),
  ]

  if (img.error) {
    return <Alert tone="red" icon={XCircle} title="Image could not be released">{img.error}</Alert>
  }
  const frame = 'relative aspect-square w-full overflow-hidden rounded-lg bg-slate-950'
  const original = img.url && <img src={img.url} alt="Decrypted chest X-ray" className="h-full w-full object-contain" />

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex rounded-lg bg-slate-100 p-0.5" role="tablist">
          {modes.map((m) => (
            <button key={m.key} role="tab" aria-selected={mode === m.key} onClick={() => setMode(m.key)}
              className={`rounded-md px-3 py-1.5 text-xs font-medium ${mode === m.key ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-700'}`}>
              {m.label}
            </button>
          ))}
        </div>
        {mode !== 'original' && predictionId && (
          <label className="flex items-center gap-2 text-xs text-slate-500">
            Heatmap opacity
            <input type="range" min="0" max="1" step="0.05" value={opacity} onChange={(e) => setOpacity(+e.target.value)} className="w-28 accent-teal-700" />
          </label>
        )}
      </div>

      {(img.loading || !img.url) ? (
        <div className={`${frame} flex items-center justify-center text-slate-400`}><Spinner className="h-6 w-6" /></div>
      ) : mode === 'side' ? (
        <div className="grid grid-cols-2 gap-2">
          <div className={frame}>{original}</div>
          <div className={frame}>{original}{heat.url && <img src={heat.url} alt="Grad-CAM heatmap" className="absolute inset-0 h-full w-full object-contain" style={{ opacity }} />}</div>
        </div>
      ) : (
        <div className={frame}>
          {original}
          {mode === 'overlay' && heat.url && (
            <img src={heat.url} alt="Grad-CAM heatmap overlay" className="absolute inset-0 h-full w-full object-contain" style={{ opacity }} />
          )}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
        <Badge tone="green" icon={CheckCircle2}>Decrypted after integrity verification</Badge>
        {predictionId && (
          <span>Warm colours mark regions that most influenced the model{isDemo ? ' (illustrative heatmap in demo mode)' : ''}. They are not lesion annotations.</span>
        )}
      </div>
    </div>
  )
}

export function IntegritySteps({ result }) {
  if (!result) return null
  return (
    <div className="space-y-3">
      <Alert tone={result.ok ? 'green' : 'red'} icon={result.ok ? CheckCircle2 : XCircle}
        title={result.ok ? 'Integrity verified' : 'Integrity check FAILED'}>
        {result.ok
          ? 'The image decrypted with a valid AES-GCM tag, and its SHA-256 matches the signed reference hash.'
          : `Verification stopped at "${result.failed_stage}". The image was modified, or its metadata was tampered with.`}
      </Alert>
      <ol className="space-y-2">
        {result.steps?.map((s, i) => (
          <li key={s.key} className="flex items-start gap-3 rounded-lg border border-slate-100 px-3 py-2.5">
            {s.ok ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" /> : <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />}
            <div className="min-w-0 text-sm">
              <p className="font-medium text-slate-800">{i + 1}. {s.name}</p>
              <p className="text-xs text-slate-500">{s.detail}</p>
            </div>
          </li>
        ))}
      </ol>
      {result.computed_sha256 && (
        <div className="grid gap-2 text-xs sm:grid-cols-2">
          <div><p className="text-slate-500">Reference SHA-256</p><p className="mono text-slate-700">{result.reference_sha256}</p></div>
          <div><p className="text-slate-500">Recomputed SHA-256</p><p className="mono text-slate-700">{result.computed_sha256}</p></div>
        </div>
      )}
    </div>
  )
}
