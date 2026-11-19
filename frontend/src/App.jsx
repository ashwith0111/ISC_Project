import { Navigate, Route, Routes } from 'react-router-dom'
import { Loading } from './components/ui'
import { homeFor, useAuth } from './hooks/useAuth'
import AppLayout from './layouts/AppLayout'
import AdminDashboard from './pages/admin/AdminDashboard'
import AdminPermissions from './pages/admin/AdminPermissions'
import AdminUsers from './pages/admin/AdminUsers'
import AuditLogs from './pages/admin/AuditLogs'
import SecurityEvents from './pages/admin/SecurityEvents'
import ForgotPassword from './pages/auth/ForgotPassword'
import Login from './pages/auth/Login'
import Register from './pages/auth/Register'
import ResetPassword from './pages/auth/ResetPassword'
import DoctorAnalyses from './pages/doctor/DoctorAnalyses'
import DoctorDashboard from './pages/doctor/DoctorDashboard'
import DoctorPatientDetail from './pages/doctor/DoctorPatientDetail'
import DoctorPatients from './pages/doctor/DoctorPatients'
import DoctorReports from './pages/doctor/DoctorReports'
import NewAnalysis from './pages/patient/NewAnalysis'
import PatientDashboard from './pages/patient/PatientDashboard'
import PatientReports from './pages/patient/PatientReports'
import ScanHistory from './pages/patient/ScanHistory'
import NotFound from './pages/shared/NotFound'
import Profile from './pages/shared/Profile'
import ScanDetail from './pages/shared/ScanDetail'
import SecurityCentre from './pages/shared/SecurityCentre'
import VerifyReport from './pages/shared/VerifyReport'

/** Client-side route guard for navigation only. The backend enforces authorization on every request. */
function Protected({ roles, children }) {
  const { user, loading } = useAuth()
  if (loading) return <Loading label="Restoring secure session…" />
  if (!user) return <Navigate to="/login" replace />
  if (roles && !roles.includes(user.role)) return <Navigate to={homeFor(user.role)} replace />
  return children
}

function PublicOnly({ children }) {
  const { user, loading } = useAuth()
  if (loading) return <Loading />
  return user ? <Navigate to={homeFor(user.role)} replace /> : children
}

export default function App() {
  const { user } = useAuth()
  return (
    <Routes>
      <Route path="/login" element={<PublicOnly><Login /></PublicOnly>} />
      <Route path="/register" element={<PublicOnly><Register /></PublicOnly>} />
      <Route path="/forgot-password" element={<PublicOnly><ForgotPassword /></PublicOnly>} />
      <Route path="/reset-password" element={<ResetPassword />} />

      <Route element={<Protected><AppLayout /></Protected>}>
        <Route path="/patient" element={<Protected roles={['patient']}><PatientDashboard /></Protected>} />
        <Route path="/patient/analysis/new" element={<Protected roles={['patient']}><NewAnalysis /></Protected>} />
        <Route path="/patient/history" element={<Protected roles={['patient']}><ScanHistory /></Protected>} />
        <Route path="/patient/reports" element={<Protected roles={['patient']}><PatientReports /></Protected>} />

        <Route path="/doctor" element={<Protected roles={['doctor']}><DoctorDashboard /></Protected>} />
        <Route path="/doctor/patients" element={<Protected roles={['doctor']}><DoctorPatients /></Protected>} />
        <Route path="/doctor/patients/:id" element={<Protected roles={['doctor']}><DoctorPatientDetail /></Protected>} />
        <Route path="/doctor/analyses" element={<Protected roles={['doctor']}><DoctorAnalyses /></Protected>} />
        <Route path="/doctor/reports" element={<Protected roles={['doctor']}><DoctorReports /></Protected>} />

        <Route path="/admin" element={<Protected roles={['admin']}><AdminDashboard /></Protected>} />
        <Route path="/admin/users" element={<Protected roles={['admin']}><AdminUsers /></Protected>} />
        <Route path="/admin/permissions" element={<Protected roles={['admin']}><AdminPermissions /></Protected>} />
        <Route path="/admin/audit-logs" element={<Protected roles={['admin']}><AuditLogs /></Protected>} />
        <Route path="/admin/security-events" element={<Protected roles={['admin']}><SecurityEvents /></Protected>} />

        <Route path="/scans/:id" element={<Protected roles={['patient', 'doctor']}><ScanDetail /></Protected>} />
        <Route path="/verify" element={<VerifyReport />} />
        <Route path="/security" element={<SecurityCentre />} />
        <Route path="/profile" element={<Profile />} />
      </Route>

      <Route path="/" element={<Navigate to={user ? homeFor(user.role) : '/login'} replace />} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  )
}
