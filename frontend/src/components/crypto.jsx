import { EyeOff } from 'lucide-react'
import { useApi } from '../hooks/useApi'
import { Security } from '../services/api'
import { ErrorState, Loading } from './ui'

export function CryptoWorkflow({ xrayId }) {
  const { data, loading, error, reload } = useApi(() => Security.workflow(xrayId), [xrayId])
  if (loading) return <Loading />
  if (error) return <ErrorState message={error} onRetry={reload} />
  return (
    <div>
      <p className="mb-4 flex items-center gap-2 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
        <EyeOff className="h-4 w-4 text-slate-400" /> Public parameters only. AES keys and RSA private keys are never shown or sent to the browser.
      </p>
      <ol className="relative space-y-4 border-l border-slate-200 pl-6">
        {data.steps.map((s) => (
          <li key={s.step} className="relative">
            <span className="absolute top-0.5 -left-[33px] flex h-5 w-5 items-center justify-center rounded-full bg-navy-900 text-[10px] font-semibold text-white">{s.step}</span>
            <p className="text-sm font-medium text-slate-900">{s.title}</p>
            <p className="text-xs text-slate-500">{s.detail}</p>
            {s.value && <p className="mono mt-1 rounded bg-slate-50 px-2 py-1 text-slate-700">{s.value}</p>}
          </li>
        ))}
      </ol>
    </div>
  )
}
