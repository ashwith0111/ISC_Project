import { FileSignature, Fingerprint, KeyRound, Lock, ShieldCheck } from 'lucide-react'

const POINTS = [
  { icon: Lock, title: 'AES-256-GCM encryption', text: 'Every X-ray is encrypted at rest with a unique key.' },
  { icon: KeyRound, title: 'RSA-OAEP key protection', text: 'Image keys are wrapped with a 3072-bit RSA key.' },
  { icon: Fingerprint, title: 'SHA-256 integrity', text: 'Tampering is detected before any image is used.' },
  { icon: FileSignature, title: 'RSA-PSS signed reports', text: 'Reports can be independently verified.' },
]

export default function AuthLayout({ title, subtitle, children }) {
  return (
    <div className="flex min-h-screen bg-white">
      <aside className="relative hidden w-[44%] max-w-xl flex-col justify-between bg-navy-900 p-10 text-white lg:flex">
        <div className="flex items-center gap-2.5">
          <div className="rounded-lg bg-white/10 p-2"><ShieldCheck className="h-5 w-5 text-teal-300" /></div>
          <span className="text-lg font-semibold tracking-tight">MedSecure AI</span>
        </div>
        <div>
          <h2 className="text-2xl leading-snug font-semibold">Secure AI analysis of chest X-rays,<br />protected end to end.</h2>
          <ul className="mt-8 space-y-5">
            {POINTS.map(({ icon: Icon, title: t, text }) => (
              <li key={t} className="flex gap-3">
                <div className="mt-0.5 rounded-md bg-white/10 p-1.5"><Icon className="h-4 w-4 text-teal-300" /></div>
                <div><p className="text-sm font-medium">{t}</p><p className="text-sm text-navy-200">{text}</p></div>
              </li>
            ))}
          </ul>
        </div>
        <p className="text-xs text-navy-300">Academic demonstration of information security and cryptography. Not a medical device.</p>
      </aside>
      <main className="flex flex-1 items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm">
          <div className="mb-8 flex items-center gap-2 lg:hidden">
            <div className="rounded-lg bg-navy-900 p-2"><ShieldCheck className="h-5 w-5 text-teal-300" /></div>
            <span className="text-lg font-semibold text-navy-900">MedSecure AI</span>
          </div>
          <h1 className="text-xl font-semibold text-slate-900">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
          <div className="mt-7">{children}</div>
        </div>
      </main>
    </div>
  )
}
