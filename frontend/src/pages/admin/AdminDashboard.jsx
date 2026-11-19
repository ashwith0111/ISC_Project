import { Brain, FileText, ScanLine, ScrollText, ShieldAlert, Stethoscope, UserCog, Users } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Alert, Badge, Card, ErrorState, Loading, PageHeader, StatCard } from '../../components/ui'
import { useApi } from '../../hooks/useApi'
import { Admin } from '../../services/api'

// Validated with the dataviz palette checker (light mode): lightness, chroma, CVD and contrast all pass.
const SERIES = '#2a78d6'
const CLASS_COLORS = { NORMAL: '#2a78d6', PNEUMONIA: '#eb6834' }
const AXIS = { fontSize: 11, fill: '#64748b' }
const GRID = '#eef2f6'

function ChartTooltip({ active, payload, label, unit }) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-md">
      <p className="text-slate-500">{label}</p>
      <p className="font-semibold tabular-nums text-slate-900">{payload[0].value} {unit}</p>
    </div>
  )
}

function ChartCard({ title, subtitle, rows, columns, children }) {
  const [table, setTable] = useState(false)
  return (
    <Card title={title} subtitle={subtitle} action={
      <button onClick={() => setTable(!table)} className="text-xs text-navy-600 hover:underline">{table ? 'Show chart' : 'Show table'}</button>}>
      {table ? (
        <div className="max-h-56 overflow-y-auto">
          <table className="w-full text-xs">
            <thead><tr>{columns.map((c) => <th key={c[0]} className="py-1 text-left font-medium text-slate-500">{c[1]}</th>)}</tr></thead>
            <tbody>{rows.map((r, i) => <tr key={i} className="border-t border-slate-100">{columns.map((c) => <td key={c[0]} className="py-1 tabular-nums text-slate-700">{r[c[0]]}</td>)}</tr>)}</tbody>
          </table>
        </div>
      ) : <div className="h-56">{children}</div>}
    </Card>
  )
}

function DailyBars({ data, unit }) {
  const rows = data.map((d) => ({ ...d, day: new Date(d.date).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) }))
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={rows} margin={{ top: 8, right: 4, left: -20, bottom: 0 }} barCategoryGap={2}>
        <CartesianGrid vertical={false} stroke={GRID} />
        <XAxis dataKey="day" tick={AXIS} tickLine={false} axisLine={{ stroke: '#cbd5e1' }} interval={1} />
        <YAxis allowDecimals={false} tick={AXIS} tickLine={false} axisLine={false} />
        <Tooltip cursor={{ fill: 'rgba(15,23,42,0.04)' }} content={<ChartTooltip unit={unit} />} />
        <Bar dataKey="count" fill={SERIES} radius={[4, 4, 0, 0]} maxBarSize={28} />
      </BarChart>
    </ResponsiveContainer>
  )
}

export default function AdminDashboard() {
  const { data, loading, error, reload } = useApi(() => Admin.dashboard())
  if (loading) return <Loading />
  if (error) return <ErrorState message={error} onRetry={reload} />
  const { users, totals, model } = data
  const dist = ['NORMAL', 'PNEUMONIA'].map((label) => ({
    label, name: label === 'NORMAL' ? 'Normal' : 'Pneumonia', count: data.prediction_distribution.find((p) => p.label === label)?.count || 0,
  }))

  return (
    <>
      <PageHeader title="System overview" description="Platform activity, security posture and model status." />
      {totals.open_security_events > 0 && (
        <div className="mb-5"><Alert tone="amber" icon={ShieldAlert} title={`${totals.open_security_events} open security event${totals.open_security_events > 1 ? 's' : ''}`}>
          <Link to="/admin/security-events" className="underline">Review security events</Link>
        </Alert></div>
      )}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Users" value={users.total} icon={Users} hint={`${users.patients} patients · ${users.doctors} doctors · ${users.admins} admins`} />
        <StatCard label="Encrypted X-rays" value={totals.xrays} icon={ScanLine} tone="teal" />
        <StatCard label="AI analyses" value={totals.predictions} icon={Brain} tone="green" hint={`${totals.reports} signed reports`} />
        <StatCard label="Audit entries" value={totals.audit_entries} icon={ScrollText} tone="amber" hint={<Link to="/admin/audit-logs" className="text-navy-600 hover:underline">Verify hash chain</Link>} />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <ChartCard title="X-ray uploads" subtitle="Per day, last 14 days" rows={data.uploads_per_day} columns={[['date', 'Date'], ['count', 'Uploads']]}>
          <DailyBars data={data.uploads_per_day} unit="uploads" />
        </ChartCard>
        <ChartCard title="Failed sign-in attempts" subtitle="Per day, last 14 days" rows={data.failed_logins_per_day} columns={[['date', 'Date'], ['count', 'Failed logins']]}>
          <DailyBars data={data.failed_logins_per_day} unit="failed logins" />
        </ChartCard>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <ChartCard title="Prediction distribution" subtitle="All analyses to date" rows={dist} columns={[['name', 'Class'], ['count', 'Analyses']]}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={dist} layout="vertical" margin={{ top: 16, right: 36, left: 8, bottom: 0 }} barCategoryGap={18}>
              <XAxis type="number" hide allowDecimals={false} />
              <YAxis type="category" dataKey="name" tick={{ ...AXIS, fontSize: 12, fill: '#334155' }} tickLine={false} axisLine={false} width={72} />
              <Tooltip cursor={{ fill: 'rgba(15,23,42,0.04)' }} content={<ChartTooltip unit="analyses" />} />
              <Bar dataKey="count" radius={[0, 4, 4, 0]} maxBarSize={30}>
                {dist.map((d) => <Cell key={d.label} fill={CLASS_COLORS[d.label]} />)}
                <LabelList dataKey="count" position="right" style={{ fontSize: 12, fill: '#0f172a', fontWeight: 600 }} />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <Card title="AI model" className="lg:col-span-2" subtitle={model.reason}>
          <div className="mb-4 flex flex-wrap items-center gap-2">
            {model.mode === 'demo' ? <Badge tone="red">DEMO MODE</Badge> : <Badge tone="green">Trained model loaded</Badge>}
            <Badge tone="slate">{model.model_version}</Badge>
            {model.architecture && <Badge tone="blue">{model.architecture}</Badge>}
            <Badge tone="slate">device: {model.device}</Badge>
            <Badge tone="slate">uncertainty &lt; {Math.round(model.uncertainty_threshold * 100)}%</Badge>
          </div>
          {model.metrics?.test ? (
            <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
              {['accuracy', 'precision', 'recall', 'specificity', 'f1', 'auroc'].map((k) => (
                <div key={k} className="rounded-lg bg-slate-50 px-3 py-2.5">
                  <dt className="text-xs text-slate-500 capitalize">{k === 'recall' ? 'Sensitivity (recall)' : k === 'f1' ? 'F1-score' : k === 'auroc' ? 'AUROC' : k}</dt>
                  <dd className="text-lg font-semibold tabular-nums text-slate-900">{(model.metrics.test[k] * 100).toFixed(1)}%</dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="text-sm text-slate-500">No independent test metrics yet. Train both models and run <code className="rounded bg-slate-100 px-1">ml/evaluation/evaluate.py --promote</code> to record them here.</p>
          )}
        </Card>
      </div>

      <div className="mt-6 grid gap-4 sm:grid-cols-3">
        <Link to="/admin/users" className="card flex items-center gap-3 p-4 hover:border-navy-200"><Users className="h-5 w-5 text-navy-600" /><span className="text-sm font-medium">Manage users</span></Link>
        <Link to="/admin/permissions" className="card flex items-center gap-3 p-4 hover:border-navy-200"><UserCog className="h-5 w-5 text-navy-600" /><span className="text-sm font-medium">Access permissions</span></Link>
        <Link to="/admin/security-events" className="card flex items-center gap-3 p-4 hover:border-navy-200"><Stethoscope className="h-5 w-5 text-navy-600" /><span className="text-sm font-medium">Security events</span></Link>
      </div>
      <p className="mt-6 flex items-center gap-1.5 text-xs text-slate-500"><FileText className="h-3.5 w-3.5" /> Administrators see metadata and statistics only. Medical images and reports cannot be decrypted with administrator rights.</p>
    </>
  )
}
