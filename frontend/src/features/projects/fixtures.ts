/** Fausse API des projets pour les tests : mêmes règles que le serveur, en mémoire. */
import { STUDIOS } from '@/features/catalog/fixtures'
import type { Montage } from '@/features/assembly/api'
import { makeMontage } from '@/features/assembly/fixtures'
import type { Storyboard } from '@/features/storyboard/api'

import {
  IN_PROGRESS,
  type Project,
  type ProjectSummary,
  type RecentProject,
  type StepData,
} from './api'

export const PROJECT_ID = '0b6d6a2e-1c1f-4b5e-9a51-6d1f3c2a1001'
const DATE = '2026-12-19T10:00:00Z'

export function makeProject(done = 0, changes: Partial<Project> = {}): Project {
  const [studio] = STUDIOS
  if (!studio) throw new Error('catalogue de test vide')
  return refresh({
    id: PROJECT_ID,
    name: 'Sérum Éclat',
    status: 'draft',
    studio: { id: studio.id, name: studio.name, image_url: null },
    current_step: 'product',
    current_step_label: '',
    progress: 0,
    version: done,
    cover_url: null,
    created_at: DATE,
    updated_at: DATE,
    ratio: '9:16',
    target_duration_s: null,
    video_quality: '360p',
    can_change_quality: true,
    product_id: null,
    settings: {},
    steps: studio.steps.map((step, index) => ({
      ...step,
      status: index < done ? ('done' as const) : ('todo' as const),
      is_open: false,
      data: {},
      validated_at: null,
      updated_at: DATE,
    })),
    ...changes,
  })
}

function refresh(project: Project): Project {
  const firstTodo = project.steps.findIndex((step) => step.status === 'todo')
  const open = firstTodo === -1 ? project.steps.length : firstTodo
  const current = project.steps[Math.min(open, project.steps.length - 1)]
  return {
    ...project,
    current_step: current?.key ?? 'product',
    current_step_label: current?.label ?? '',
    progress: Math.round((100 * open) / project.steps.length),
    steps: project.steps.map((step, index) => ({ ...step, is_open: index <= open })),
  }
}

const EMPTY_BOARD: Storyboard = {
  shots: [],
  duration_s: 0,
  approved: 0,
  quality: '360p',
  roles: [],
  has_product: false,
  setting: null,
  sheets: [],
  estimate: { video: 0, voice: 0, lipsync: 0, total: 0 },
  breakdown: {
    needed: false,
    on_validate: false,
    videos: 3,
    outdated: false,
    credits: 1,
    model: 'Gemini 2.5 Flash',
    job: null,
  },
  notices: [],
}

export class FakeProjects {
  projects: Project[]
  calls: { method: string; path: string; body: unknown; workspace: string | null }[] = []
  /** Prochain enregistrement refusé ; « toujours » : tous. */
  failNextSave: boolean | 'toujours' = false
  /** Projets en cours rangés dans d'autres espaces de l'utilisateur (« Reprendre »). */
  elsewhere: RecentProject[] = []
  /** Étape Aperçu & Export. */
  montage: Montage = makeMontage()
  private clock = 0

  constructor(projects: Project[] = []) {
    this.projects = projects
  }

  saves(): StepData[] {
    return this.calls
      .filter(({ method }) => method === 'PUT')
      .map(({ body }) => (body as { data: StepData }).data)
  }

  /** undefined si le chemin n'est pas celui d'un projet. */
  reply(path: string, init: RequestInit = {}): Response | undefined {
    const url = new URL(path, 'http://test')
    if (url.pathname === '/api/me/projects/recent') return this.recent(init)
    // Solde montré sous les réglages du projet.
    if (url.pathname === '/api/credits/balance')
      return json({ balance: 50, reserved: 0, available: 50 })
    if (!url.pathname.startsWith('/api/projects')) return undefined
    const method = init.method ?? 'GET'
    const body: unknown = typeof init.body === 'string' ? JSON.parse(init.body) : undefined
    const workspace = new Headers(init.headers).get('X-Workspace-Id')
    if (url.pathname === '/api/projects/estimate-video') {
      // 1 crédit la seconde en 360p, 3 en 720p.
      const { duration_s } = body as { duration_s: number }
      return json({
        duration_s,
        qualities: [
          { quality: '360p', credits: duration_s },
          { quality: '720p', credits: duration_s * 3 },
        ],
      })
    }
    this.calls.push({ method, path, body, workspace })

    const [id, , step, action] = url.pathname.split('/').slice(3)
    if (!id) return method === 'POST' ? this.add(makeProject()) : this.list(url.searchParams)
    const index = this.projects.findIndex((project) => project.id === id)
    const project = this.projects[index]
    if (!project) return error(404, 'project_not_found', 'Projet introuvable.')
    const at = project.steps.findIndex(({ key }) => key === step)
    const store = (next: Project) => {
      const stored = refresh(next)
      this.projects[index] = stored
      return json(stored)
    }

    // Étape Script (testée à part, dans scripts.test.tsx) : encore aucune version.
    if (url.pathname.endsWith('/script'))
      return json({
        kind: 'monologue',
        kind_label: 'Monologue face caméra',
        target_duration_s: 30,
        roles: [],
        versions: [],
        hooks: [],
        notes: [],
        job: null,
      })
    // Étape Storyboard (testée à part, dans storyboard.test.tsx) : encore aucun plan.
    if (url.pathname.endsWith('/shots')) return json(EMPTY_BOARD)
    if (url.pathname.endsWith('/montage')) return json(this.montage)
    if (method === 'GET') return json(project)
    if (method === 'PATCH') return store({ ...project, ...(body as Partial<Project>) })
    if (method === 'DELETE') {
      this.projects.splice(index, 1)
      return new Response(null, { status: 204 })
    }
    if (url.pathname.endsWith('/duplicate'))
      return this.add({ ...project, id: crypto.randomUUID(), name: `${project.name} (copie)` })
    if (method === 'PUT') {
      if (this.failNextSave) {
        if (this.failNextSave !== 'toujours') this.failNextSave = false
        return error(500, 'internal_error', 'Une erreur interne est survenue.')
      }
      this.clock += 1
      const updated_at = `2026-12-19T11:00:${String(this.clock).padStart(2, '0')}Z`
      const { data } = body as { data: StepData }
      store({
        ...project,
        steps: project.steps.map((s, i) => (i === at ? { ...s, data, updated_at } : s)),
      })
      return json({ updated_at })
    }
    return store({
      ...project,
      steps: project.steps.map((s, i) => {
        if (action === 'validate') return i === at ? { ...s, status: 'done' } : s
        return i >= at ? { ...s, status: 'todo' } : s
      }),
    })
  }

  /** Mes projets en cours, tous espaces : ceux de l'espace actif, puis ceux d'ailleurs. */
  private recent(init: RequestInit) {
    const id = new Headers(init.headers).get('X-Workspace-Id') ?? 'espace-actif'
    const here = this.projects
      .filter((project) => IN_PROGRESS.includes(project.status))
      .map((project) => ({ ...project, workspace: { id, name: 'Lumi Skin', kind: 'brand' } }))
    return json([...here, ...this.elsewhere])
  }

  private add(project: Project) {
    this.projects.unshift(project)
    return json(project, 201)
  }

  private list(params: URLSearchParams) {
    const statuses = params.getAll('status')
    const q = (params.get('q') ?? '').toLowerCase()
    const offset = Number(params.get('offset'))
    const found: ProjectSummary[] = this.projects.filter(
      (project) =>
        (statuses.length === 0 || statuses.includes(project.status)) &&
        project.name.toLowerCase().includes(q),
    )
    return json({
      items: found.slice(offset, offset + Number(params.get('limit'))),
      total: found.length,
    })
  }
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status })
}

function error(status: number, code: string, message: string): Response {
  return json({ error: { code, message } }, status)
}
