import { ArrowLeft } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { ReportsTable } from '../../components/reports'
import { ScansTable } from '../../components/scans'
import { Card, ErrorState, Loading, PageHeader, fmtDay } from '../../components/ui'
import { useApi } from '../../hooks/useApi'
import { Doctor } from '../../services/api'

export default function DoctorPatientDetail() {
  const { id } = useParams()
  const { data, loading, error, reload } = useApi(() => Doctor.patient(id), [id])
  if (loading) return <Loading />
  if (error) return <ErrorState message={error} onRetry={reload} />
  return (
    <>
      <Link to="/doctor/patients" className="mb-3 flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="h-4 w-4" /> Patients</Link>
      <PageHeader title={data.full_name}
        description={`Pseudonymous ID ${data.pseudonym_id}${data.sex ? ` · ${data.sex}` : ''}${data.date_of_birth ? ` · born ${fmtDay(data.date_of_birth)}` : ''}`} />
      <Card title="X-ray history" bodyClass=""><ScansTable scans={data.scans} /></Card>
      <Card title="Reports" className="mt-6" bodyClass=""><ReportsTable reports={data.reports} /></Card>
    </>
  )
}
