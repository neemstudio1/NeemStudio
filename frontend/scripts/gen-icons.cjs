// Génère src/components/ui/icons.ts à partir de data.js (ICONS) du prototype.
// Usage : node scripts/gen-icons.cjs <dossier du prototype> src/components/ui/icons.ts
const vm = require('vm'),
  fs = require('fs'),
  path = require('path')
const [, , proto, out] = process.argv
const ctx = {
  window: {},
  document: {},
  localStorage: { getItem: () => null },
  matchMedia: () => ({ matches: false }),
}
vm.createContext(ctx)
vm.runInContext(fs.readFileSync(path.join(proto, 'data.js'), 'utf8') + ';globalThis.__I=ICONS', ctx)
const I = ctx.__I
const body = Object.keys(I)
  .map((k) => `  ${k}: ${JSON.stringify(I[k])},`)
  .join('\n')
fs.writeFileSync(
  out,
  `// Généré depuis le prototype V19 (data.js → ICONS) par scripts/gen-icons.cjs. Ne pas éditer à la main :
// tracés SVG 24×24, trait 1,7, couleur héritée (currentColor).
export const ICONS = {
${body}
} as const

export type IconName = keyof typeof ICONS
`,
)
console.log(Object.keys(I).length, 'icônes')
