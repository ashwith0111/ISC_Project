import {
  Activity, FileSearch, FileText, History, LayoutDashboard, Lock, LogOut, Menu, ScanLine, ScrollText,
  Settings, ShieldAlert, ShieldCheck, Stethoscope, Upload, UserCog, Users, X,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'
import { Badge } from '../components/ui'

const NAV = {
  patient: [
    { to: '/patient', label: 'Dashboard', icon: LayoutDashboard, end: true },
    { to: '/patient/analysis/new', label: 'New X-ray Analysis', icon: Upload },
    { to: '/patient/history', label: 'Scan History', icon: History },
    { to: '/patient/reports', label: 'Medical Reports', icon: FileText },
    { to: '/verify', label: 'Verify Report', icon: FileSearch },
    { to: '/security', label: 'Security Centre', icon: ShieldCheck },
    { to: '/profile', label: 'Profile', icon: Settings },
  ],
  doctor: [
    { to: '/doctor', label: 'Overview', icon: LayoutDashboard, end: true },
    { to: '/doctor/patients', label: 'Patient Records', icon: Stethoscope },
    { to: '/doctor/analyses', label: 'AI Analysis', icon: ScanLine },
    { to: '/doctor/reports', label: 'Reports', icon: FileText },
    { to: '/verify', label: 'Verify Report', icon: FileSearch },
    { to: '/security', label: 'Security Centre', icon: ShieldCheck },
    { to: '/profile', label: 'Settings', icon: Settings },
  ],
  admin: [
    { to: '/admin', label: 'Overview', icon: LayoutDashboard, end: true },
    { to: '/admin/users', label: 'Users', icon: Users },
    { to: '/admin/permissions', label: 'Access Permissions', icon: UserCog },
    { to: '/admin/audit-logs', label: 'Audit Logs', icon: ScrollText },
    { to: '/admin/security-events', label: 'Security Events', icon: ShieldAlert },
    { to: '/security', label: 'Security Centre', icon: ShieldCheck },
    { to: '/profile', label: 'Settings', icon: Settings },
  ],
}
const ROLE_LABEL = { patient: 'Patient', doctor: 'Doctor', admin: 'Administrator' }

function SessionTimer({ expiresAt }) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 15000); return () => clearInterval(t) }, [])
  if (!expiresAt) return null
  const mins = Math.max(0, Math.round((expiresAt - now) / 60000))
  return (
    <span className={`hidden items-center gap-1.5 text-xs sm:flex ${mins <= 5 ? 'text-amber-700' : 'text-slate-500'}`} title="JWT session expiry">
      <Lock className="h-3.5 w-3.5" /> Session {mins} min
    </span>
  )
}

export default function AppLayout() {
  const { user, logout, expiresAt } = useAuth()
  const [open, setOpen] = useState(false)
  const nav = NAV[user.role] || []
  const navigate = useNavigate()
  const location = useLocation()
  useEffect(() => setOpen(false), [location.pathname])

  const doLogout = async () => { await logout(); navigate('/login') }
  const initials = user.full_name.split(' ').map((p) => p[0]).slice(0, 2).join('').toUpperCase()

  const sidebar = (
    <nav className="flex h-full flex-col bg-navy-900 text-navy-100">
      <div className="flex h-16 items-center gap-2.5 px-5">
        <div className="rounded-lg bg-white/10 p-1.5"><ShieldCheck className="h-5 w-5 text-teal-300" /></div>
        <span className="text-[15px] font-semibold tracking-tight text-white">MedSecure AI</span>
      </div>
      <p className="px-5 pt-2 pb-2 text-[11px] font-semibold tracking-wider text-navy-300 uppercase">{ROLE_LABEL[user.role]} portal</p>
      <ul className="flex-1 space-y-0.5 px-3">
        {nav.map(({ to, label, icon: Icon, end }) => (
          <li key={to}>
            <NavLink to={to} end={end}
              className={({ isActive }) => `flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors ${isActive ? 'bg-white/10 font-medium text-white' : 'text-navy-200 hover:bg-white/5 hover:text-white'}`}>
              <Icon className="h-4 w-4" aria-hidden /> {label}
            </NavLink>
          </li>
        ))}
      </ul>
      <div className="m-3 rounded-lg bg-white/5 p-3 text-xs text-navy-200">
        <div className="flex items-center gap-2 font-medium text-teal-200"><Activity className="h-3.5 w-3.5" /> Protected session</div>
        <p className="mt-1 leading-relaxed">TLS · JWT · RBAC enforced on every request</p>
      </div>
      <button onClick={doLogout} className="mx-3 mb-4 flex items-center gap-3 rounded-lg px-3 py-2 text-sm text-navy-200 hover:bg-white/5 hover:text-white">
        <LogOut className="h-4 w-4" /> Logout
      </button>
    </nav>
  )

  return (
    <div className="min-h-screen">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 lg:block">{sidebar}</aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-slate-900/40" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-64">{sidebar}</aside>
          <button className="absolute top-4 left-[16.5rem] rounded-md bg-white p-1.5" onClick={() => setOpen(false)} aria-label="Close menu"><X className="h-4 w-4" /></button>
        </div>
      )}
      <div className="lg:pl-60">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-slate-200 bg-white/90 px-4 backdrop-blur sm:px-6">
          <button className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100 lg:hidden" onClick={() => setOpen(true)} aria-label="Open menu"><Menu className="h-5 w-5" /></button>
          <div className="hidden lg:block" />
          <div className="flex items-center gap-4">
            <SessionTimer expiresAt={expiresAt} />
            <div className="flex items-center gap-2.5">
              <div className="text-right">
                <p className="text-sm leading-tight font-medium text-slate-800">{user.full_name}</p>
                <p className="text-xs leading-tight text-slate-500">{user.patient_pseudonym || user.email}</p>
              </div>
              <div className="flex h-9 w-9 items-center justify-center rounded-full bg-navy-100 text-xs font-semibold text-navy-800">{initials}</div>
              <Badge tone={user.role === 'admin' ? 'amber' : user.role === 'doctor' ? 'teal' : 'blue'} className="hidden sm:inline-flex">{ROLE_LABEL[user.role]}</Badge>
            </div>
          </div>
        </header>
        <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:py-8"><Outlet /></main>
      </div>
    </div>
  )
}
