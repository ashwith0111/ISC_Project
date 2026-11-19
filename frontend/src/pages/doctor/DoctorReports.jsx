import { FileSearch } from 'lucide-react'
import { Link } from 'react-router-dom'
import { ReportsTable } from '../../components/reports'
import { Button, Card, ErrorState, Loading, PageHeader } from '../../components/ui'
import { useApi } from '../../hooks/useApi'
import { Doctor } from '../../services/api'

export default function DoctorReports() {
  const { data, loading, error, reload } = useApi(() => Doctor.reports())
  return (
    <>
      <PageHeader title="Reports" description="Digitally signed reports for your authorized patients. Verify signatures before relying on a report."
        actions={<Link to="/verify"><Button variant="secondary" icon={FileSearch}>Verify a report file</Button></Link>} />
      <Card bodyClass="">{loading ? <Loading /> : error ? <div className="p-5"><ErrorState message={error} onRetry={reload} /></div> : <ReportsTable reports={data} showPatient />}</Card>
    </>
  )
}
