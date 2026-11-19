import { Upload } from 'lucide-react'
import { Link } from 'react-router-dom'
import { ScansTable } from '../../components/scans'
import { Button, Card, ErrorState, Loading, PageHeader } from '../../components/ui'
import { useApi } from '../../hooks/useApi'
import { Patient } from '../../services/api'

export default function ScanHistory() {
  const { data, loading, error, reload } = useApi(() => Patient.history())
  const upload = <Link to="/patient/analysis/new"><Button icon={Upload}>Upload X-ray</Button></Link>
  return (
    <>
      <PageHeader title="Scan history" description="All your chest X-rays. Each one is stored encrypted, and its integrity is verified whenever it is opened." actions={upload} />
      <Card bodyClass="">
        {loading ? <Loading /> : error ? <div className="p-5"><ErrorState message={error} onRetry={reload} /></div> : <ScansTable scans={data} emptyAction={upload} />}
      </Card>
    </>
  )
}
