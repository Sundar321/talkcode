// Version helpers for the update notices. CHANGELOG.md has one line per release: "## 0.1.5 - what changed".

const parts = (v: string) => v.split('.').map(n => parseInt(n, 10) || 0)

// Is version `a` newer than version `b`?
export function newer(a: string, b: string): boolean {
  const x = parts(a)
  const y = parts(b)
  for (let i = 0; i < Math.max(x.length, y.length); i++) {
    const d = (x[i] ?? 0) - (y[i] ?? 0)
    if (d) return d > 0
  }
  return false
}

// The changelog line for `version`, or the newest line when none is given.
export function entry(changelog: string, version?: string): { version: string; note: string } | null {
  for (const m of changelog.matchAll(/^##\s+(\d+(?:\.\d+)*)\s*[-:–]\s*(.+)$/gm)) {
    if (!version || m[1] === version) return { version: m[1] ?? '', note: (m[2] ?? '').trim() }
  }
  return null
}
