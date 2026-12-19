import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Icon } from '@/components/ui/Icon'

export function ProjectsError({ onRetry }: { onRetry: () => void }) {
  return (
    <Card className="flex flex-wrap items-center gap-3 text-t2">
      <Icon name="warn" size={18} className="text-warn" />
      <p className="flex-1">Le chargement a échoué. Vérifiez votre connexion.</p>
      <Button variant="ghost" size="sm" icon="refresh" onClick={onRetry}>
        Réessayer
      </Button>
    </Card>
  )
}
