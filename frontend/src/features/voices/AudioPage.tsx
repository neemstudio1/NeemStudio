import { useState } from 'react'

import { PageHeader } from '@/components/layout/PageHeader'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { useActiveWorkspace } from '@/features/accounts/api'
import { canWriteProjects } from '@/features/accounts/roles'

import type { Voice } from './api'
import { UseVoiceModal, type UseMode } from './UseVoiceModal'
import { VoiceBrowser } from './VoiceBrowser'
import { VoiceDetail } from './VoiceDetail'

/** Onglet Audio : écouter les voix, puis commencer un projet avec celle qu'on préfère. */
export function AudioPage() {
  const workspace = useActiveWorkspace()
  const canWrite = workspace !== undefined && canWriteProjects(workspace.role)
  const [selected, setSelected] = useState<Voice | null>(null)
  const [using, setUsing] = useState<{ voice: Voice; mode: UseMode } | null>(null)

  return (
    <div className="mx-auto flex w-full max-w-[1240px] flex-col gap-6">
      <PageHeader
        title="Voix"
        description="Écoutez, comparez, puis créez votre vidéo avec la voix choisie."
      />
      <VoiceBrowser
        activeId={selected?.id}
        onSelect={setSelected}
        action={(voice) =>
          canWrite && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setSelected(voice)
                setUsing({ voice, mode: 'new' })
              }}
            >
              Utiliser
            </Button>
          )
        }
        aside={(voices) => {
          // La voix choisie, tant que les filtres la montrent ; sinon la première.
          const voice = voices.find(({ id }) => id === selected?.id) ?? voices[0]
          if (!voice) return null
          // Sur petit écran, la fenêtre « Utiliser » montre le même détail.
          return (
            <section aria-label="Voix affichée" className="sticky top-20 hidden xl:block">
              <Card className="flex flex-col gap-4">
                <VoiceDetail voice={voice} />
                {canWrite && (
                  <div className="flex flex-col gap-2">
                    <Button
                      size="lg"
                      onClick={() => {
                        setUsing({ voice, mode: 'new' })
                      }}
                    >
                      Créer un projet avec cette voix
                    </Button>
                    <Button
                      variant="ghost"
                      size="lg"
                      onClick={() => {
                        setUsing({ voice, mode: 'existing' })
                      }}
                    >
                      Ajouter à un projet en cours
                    </Button>
                  </div>
                )}
              </Card>
            </section>
          )
        }}
      />
      {using && (
        <UseVoiceModal
          voice={using.voice}
          initialMode={using.mode}
          onClose={() => {
            setUsing(null)
          }}
        />
      )}
    </div>
  )
}
