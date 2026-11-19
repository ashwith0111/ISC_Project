import { Check, Circle } from 'lucide-react'
import { PASSWORD_RULES } from './passwordRules'

export default function PasswordChecklist({ password }) {
  return (
    <ul className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
      {PASSWORD_RULES.map((r) => {
        const ok = r.test(password)
        return (
          <li key={r.label} className={`flex items-center gap-1.5 ${ok ? 'text-emerald-700' : 'text-slate-500'}`}>
            {ok ? <Check className="h-3 w-3" /> : <Circle className="h-3 w-3" />} {r.label}
          </li>
        )
      })}
    </ul>
  )
}
