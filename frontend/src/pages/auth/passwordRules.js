export const PASSWORD_RULES = [
  { test: (p) => p.length >= 10, label: 'At least 10 characters' },
  { test: (p) => /[a-z]/.test(p), label: 'A lowercase letter' },
  { test: (p) => /[A-Z]/.test(p), label: 'An uppercase letter' },
  { test: (p) => /\d/.test(p), label: 'A digit' },
  { test: (p) => /[^A-Za-z0-9]/.test(p), label: 'A symbol' },
]
export const passwordOk = (p) => PASSWORD_RULES.every((r) => r.test(p))
