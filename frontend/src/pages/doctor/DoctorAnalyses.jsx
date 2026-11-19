import { useState } from 'react'
import { ScansTable } from '../../components/scans'
import { Card, ErrorState, Loading, PageHeader } from '../../components/ui'
import { useApi } from '../../hooks/useApi'
import { Doctor } from '../../services/api'

const FILTERS = [
  { key: 'all', label: 'All', fn: () => true },
  { key: 'pending', label: 'Awaiting analysis', fn: (s) => !s.latest_prediction },
  { key: 'pneumonia', label: 'Pneumonia pattern', fn: (s) => s.latest_prediction?.label === 'PNEUMONIA' },
  { key: 'uncertain', label: 'Needs review', fn: (s) => s.latest_prediction?.is_uncertain },
]

export default function DoctorAnalyses() {
  const { data, loading, error, reload } = useApi(() => Doctor.scans())
  const [filter, setFilter] = useState('all')
  const rows = (data || []).filter(FILTERS.find((f) => f.key === filter).fn)
  return (
    <>
      <PageHeader title="AI analysis review" description="Review AI predictions and Grad-CAM explanations for your authorized patients. Open a scan to run analysis, inspect the heatmap and add comments." />
      <div className="mb-4 inline-flex rounded-lg bg-slate-100 p-0.5">
        {FILTERS.map((f) => (
          <button key={f.key} onClick={() => setFilter(f.key)} className={`rounded-md px-3 py-1.5 text-xs font-medium ${filter === f.key ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-700'}`}>{f.label}</button>
        ))}
      </div>
      <Card bodyClass="">{loading ? <Loading /> : error ? <div className="p-5"><ErrorState message={error} onRetry={reload} /></div> : <ScansTable scans={rows} showPatient />}</Card>
    </>
  )
}
