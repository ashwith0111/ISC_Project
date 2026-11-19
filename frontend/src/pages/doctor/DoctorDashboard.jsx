import { AlertTriangle, Brain, FileText, ScanLine, Stethoscope } from 'lucide-react'
import { Link } from 'react-router-dom'
import { ReportsTable } from '../../components/reports'
import { ScansTable } from '../../components/scans'
import { Alert, Card, ErrorState, Loading, PageHeader, StatCard } from '../../components/ui'
import { useApi } from '../../hooks/useApi'
import { useAuth } from '../../hooks/useAuth'
import { Doctor } from '../../services/api'

export default function DoctorDashboard() {
  const { user } = useAuth()
  const { data, loading, error, reload } = useApi(() => Doctor.dashboard())
  if (loading) return <Loading />
  if (error) return <ErrorState message={error} onRetry={reload} />
  const s = data.stats
  return (
    <>
      <PageHeader title={`Good day, ${user.full_name}`} description={`${user.specialization || 'Clinician'} portal. You see only patients who have explicitly granted you access.`} />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Assigned patients" value={s.assigned_patients} icon={Stethoscope} />
        <StatCard label="X-ray analyses" value={s.analyses} icon={Brain} tone="teal" hint={`${s.total_scans} scans in total`} />
        <StatCard label="Pneumonia patterns flagged" value={s.pneumonia_flags} icon={ScanLine} tone="amber" />
        <StatCard label="Signed reports" value={s.reports} icon={FileText} tone="green" />
      </div>
      {s.uncertain > 0 && (
        <div className="mt-6">
          <Alert tone="amber" icon={AlertTriangle} title={`${s.uncertain} low-confidence result${s.uncertain > 1 ? 's' : ''} need review`}>
            The model was uncertain about these images. Review them before relying on the output.
          </Alert>
        </div>
      )}
      <Card title="Recent patient X-rays" className="mt-6" bodyClass="" action={<Link to="/doctor/analyses" className="text-sm text-navy-600 hover:underline">View all</Link>}>
        <ScansTable scans={data.recent_scans} showPatient />
      </Card>
      <Card title="Recent reports" className="mt-6" bodyClass="" action={<Link to="/doctor/reports" className="text-sm text-navy-600 hover:underline">View all</Link>}>
        <ReportsTable reports={data.recent_reports} showPatient />
      </Card>
    </>
  )
}
