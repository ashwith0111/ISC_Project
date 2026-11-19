import { CheckCircle2, FileText, Fingerprint, Lock, ScanLine, ShieldCheck, Stethoscope, Upload, XCircle } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Disclaimer } from '../../components/medical'
import { ReportsTable } from '../../components/reports'
import { ScansTable } from '../../components/scans'
import { Button, Card, ErrorState, Loading, PageHeader, StatCard } from '../../components/ui'
import { useApi } from '../../hooks/useApi'
import { useAuth } from '../../hooks/useAuth'
import { Patient } from '../../services/api'

export default function PatientDashboard() {
  const { user } = useAuth()
  const { data, loading, error, reload } = useApi(() => Patient.dashboard())
  if (loading) return <Loading />
  if (error) return <ErrorState message={error} onRetry={reload} />
  const { stats, security } = data
  const upload = <Link to="/patient/analysis/new"><Button icon={Upload}>Upload X-ray</Button></Link>

  return (
    <>
      <PageHeader title={`Welcome, ${user.full_name.split(' ')[0]}`}
        description={`Your pseudonymous patient ID is ${data.pseudonym_id}. It appears on reports in place of your name.`}
        actions={upload} />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="X-rays uploaded" value={stats.total_uploads} icon={ScanLine} />
        <StatCard label="Analyses completed" value={stats.analyses_completed} icon={CheckCircle2} tone="teal" />
        <StatCard label="Signed reports" value={stats.reports} icon={FileText} tone="green" />
        <StatCard label="Doctors with access" value={stats.authorized_doctors} icon={Stethoscope} tone="amber" hint={<Link to="/profile" className="text-navy-600 hover:underline">Manage access</Link>} />
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-3">
        <Card title="Recent scans" className="xl:col-span-2" bodyClass="" action={<Link to="/patient/history" className="text-sm text-navy-600 hover:underline">View all</Link>}>
          <ScansTable scans={data.recent_scans} emptyAction={upload} />
        </Card>
        <Card title="Security status" subtitle="Live status of your data">
          <ul className="space-y-3 text-sm">
            <li className="flex items-center gap-3"><Lock className="h-4 w-4 text-teal-700" /><span className="flex-1">Encrypted files</span><span className="font-medium tabular-nums">{security.encrypted_files} / {security.total_files}</span></li>
            <li className="flex items-center gap-3"><Fingerprint className="h-4 w-4 text-teal-700" /><span className="flex-1">Integrity failures</span>
              <span className={`flex items-center gap-1 font-medium ${security.integrity_failures ? 'text-red-700' : 'text-emerald-700'}`}>
                {security.integrity_failures ? <XCircle className="h-4 w-4" /> : <CheckCircle2 className="h-4 w-4" />}{security.integrity_failures}</span></li>
            <li className="flex items-center gap-3"><ShieldCheck className="h-4 w-4 text-teal-700" /><span className="flex-1">Encryption</span><span className="font-medium">AES-256-GCM</span></li>
            <li className="flex items-center gap-3"><ShieldCheck className="h-4 w-4 text-teal-700" /><span className="flex-1">Key protection</span><span className="font-medium">RSA-OAEP 3072</span></li>
          </ul>
          <Link to="/security"><Button variant="secondary" className="mt-5 w-full" icon={ShieldCheck}>Open Security Centre</Button></Link>
        </Card>
      </div>

      <Card title="Recent reports" className="mt-6" bodyClass="" action={<Link to="/patient/reports" className="text-sm text-navy-600 hover:underline">View all</Link>}>
        <ReportsTable reports={data.recent_reports} />
      </Card>
      <div className="mt-6"><Disclaimer /></div>
    </>
  )
}
