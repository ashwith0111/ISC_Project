import { FileSearch } from 'lucide-react'
import { Link } from 'react-router-dom'
import { ReportsTable } from '../../components/reports'
import { Button, Card, ErrorState, Loading, PageHeader } from '../../components/ui'
import { useApi } from '../../hooks/useApi'
import { Patient } from '../../services/api'

export default function PatientReports() {
  const { data, loading, error, reload } = useApi(() => Patient.reports())
  return (
    <>
      <PageHeader title="Medical reports"
        description="Every report is digitally signed with RSA-PSS (SHA-256) before it can be downloaded. Downloads are re-verified against the stored signature."
        actions={<Link to="/verify"><Button variant="secondary" icon={FileSearch}>Verify a report file</Button></Link>} />
      <Card bodyClass="">
        {loading ? <Loading /> : error ? <div className="p-5"><ErrorState message={error} onRetry={reload} /></div> : <ReportsTable reports={data} />}
      </Card>
    </>
  )
}
