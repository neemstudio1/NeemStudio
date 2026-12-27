import { useState } from 'react'

import { Card } from '@/components/ui/Card'
import { Field } from '@/components/ui/Field'
import { SegmentedControl } from '@/components/ui/SegmentedControl'
import { toast } from '@/components/ui/toastStore'

import { useUpdateProject, type Project, type ProjectChanges, type ProjectRatio } from './api'
import { VideoQualityField } from './VideoQualityField'

const RATIOS: readonly { value: ProjectRatio; label: string }[] = [
  { value: '9:16', label: '9:16' },
  { value: '4:5', label: '4:5' },
  { value: '1:1', label: '1:1' },
  { value: '16:9', label: '16:9' },
]
const DURATIONS = [15, 30, 45, 60]
const FREE = 'libre'

/** Panneau de droite : réglages communs à toutes les étapes. */
export function ProjectSettings({ project, readOnly }: { project: Project; readOnly: boolean }) {
  const update = useUpdateProject(project.id)
  const [name, setName] = useState(project.name)
  const duration = project.target_duration_s
  const durations =
    duration === null || DURATIONS.includes(duration) ? DURATIONS : [...DURATIONS, duration]

  const save = (changes: ProjectChanges) => {
    update.mutate(changes, {
      onError: (error) => {
        toast(error.message, 'err')
      },
    })
  }
  const saveName = () => {
    const next = name.trim()
    if (next === '') setName(project.name)
    else if (next !== project.name) save({ name: next })
  }

  return (
    <Card className="flex flex-col gap-5">
      <h2 className="font-semibold">Réglages du projet</h2>
      <Field
        label="Nom du projet"
        value={name}
        maxLength={120}
        readOnly={readOnly}
        onChange={(event) => {
          setName(event.target.value)
        }}
        onBlur={saveName}
        onKeyDown={(event) => {
          if (event.key === 'Enter') event.currentTarget.blur()
        }}
      />
      {readOnly ? (
        <p className="text-sm text-t2">
          {project.ratio} · {duration === null ? 'durée libre' : `${String(duration)} s`}
        </p>
      ) : (
        <>
          <div className="flex flex-col gap-1.5">
            <span aria-hidden="true" className="text-[13px] font-medium text-t2">
              Ratio de la vidéo
            </span>
            <SegmentedControl
              label="Ratio de la vidéo"
              className="w-full"
              options={RATIOS}
              value={project.ratio}
              onChange={(ratio) => {
                save({ ratio })
              }}
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <span aria-hidden="true" className="text-[13px] font-medium text-t2">
              Durée visée
            </span>
            <SegmentedControl
              label="Durée visée"
              className="w-full flex-wrap"
              options={[
                { value: FREE, label: 'Libre' },
                ...durations.map((s) => ({ value: String(s), label: `${String(s)} s` })),
              ]}
              value={duration === null ? FREE : String(duration)}
              onChange={(value) => {
                save({ target_duration_s: value === FREE ? null : Number(value) })
              }}
            />
          </div>
        </>
      )}
      <VideoQualityField
        project={project}
        readOnly={readOnly}
        onChange={(video_quality) => {
          save({ video_quality })
        }}
      />
    </Card>
  )
}
