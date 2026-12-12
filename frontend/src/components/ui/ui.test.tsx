import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it } from 'vitest'

import { IconButton } from './IconButton'
import { ProgressBar } from './ProgressBar'
import { SegmentedControl } from './SegmentedControl'
import { Stepper } from './Stepper'
import { Toggle } from './Toggle'
import { Tooltip } from './Tooltip'

function Segmented() {
  const [value, setValue] = useState<'a' | 'b' | 'c'>('a')
  return (
    <SegmentedControl
      label="Format"
      value={value}
      onChange={setValue}
      options={[
        { value: 'a', label: '9:16' },
        { value: 'b', label: '1:1' },
        { value: 'c', label: '16:9' },
      ]}
    />
  )
}

describe('composants de base', () => {
  it('IconButton expose son libellé', () => {
    render(<IconButton icon="share" label="Partager" />)
    expect(screen.getByRole('button', { name: 'Partager' })).toBeVisible()
  })

  it('SegmentedControl se pilote au clavier', async () => {
    render(<Segmented />)
    await userEvent.tab()
    expect(screen.getByRole('radio', { name: '9:16' })).toHaveFocus()
    await userEvent.keyboard('{ArrowRight}')
    expect(screen.getByRole('radio', { name: '1:1' })).toHaveFocus()
    expect(screen.getByRole('radio', { name: '1:1' })).toBeChecked()
    await userEvent.keyboard('{ArrowLeft}{ArrowLeft}')
    expect(screen.getByRole('radio', { name: '16:9' })).toBeChecked()
    // un seul arrêt de tabulation pour tout le groupe
    expect(screen.getAllByRole('radio').filter((radio) => radio.tabIndex === 0)).toHaveLength(1)
  })

  it('Toggle est un interrupteur nommé, activable au clavier', async () => {
    function Wrapper() {
      const [on, setOn] = useState(false)
      return <Toggle label="Sous-titres" checked={on} onChange={setOn} />
    }
    render(<Wrapper />)
    const toggle = screen.getByRole('switch', { name: 'Sous-titres' })
    toggle.focus()
    await userEvent.keyboard(' ')
    expect(toggle).toBeChecked()
  })

  it('Tooltip apparaît au focus et se masque avec Échap', async () => {
    render(
      <Tooltip label="Copie le lien">
        <button type="button">Copier</button>
      </Tooltip>,
    )
    await userEvent.tab()
    const button = screen.getByRole('button', { name: 'Copier' })
    expect(button).toHaveAccessibleDescription('Copie le lien')
    expect(screen.getByRole('tooltip')).toBeVisible()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument()
  })

  it('Stepper indique l’étape en cours', () => {
    render(
      <Stepper
        steps={[{ label: 'Produit' }, { label: 'Script' }, { label: 'Casting' }]}
        current={1}
      />,
    )
    const items = screen.getAllByRole('listitem')
    expect(items[1]).toHaveAttribute('aria-current', 'step')
    expect(items[0]).toHaveTextContent('(terminée)')
  })

  it('ProgressBar borne sa valeur', () => {
    render(<ProgressBar label="Import" value={140} />)
    expect(screen.getByRole('progressbar', { name: 'Import' })).toHaveAttribute(
      'aria-valuenow',
      '100',
    )
  })
})
