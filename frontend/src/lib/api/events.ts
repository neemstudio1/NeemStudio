/** Lecture d'un flux Server-Sent Events avec fetch : contrairement à EventSource, le jeton voyage
 *  dans un en-tête, jamais dans l'adresse (qui finirait dans les journaux). */

export interface ServerEvent {
  type: string
  data: string
}

/** Au-delà de ce silence, la connexion est considérée perdue (l'API envoie un signe toutes les 15 s). */
const SILENCE_MS = 45_000

function parse(block: string): ServerEvent | undefined {
  let type = 'message'
  const data: string[] = []
  for (const line of block.split('\n')) {
    if (line.startsWith('event:')) type = line.slice(6).trim()
    else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
  }
  return data.length > 0 ? { type, data: data.join('\n') } : undefined
}

/** Appelle `onEvent` pour chaque événement, jusqu'à la fin du flux. */
export async function readEvents(
  response: Response,
  onEvent: (event: ServerEvent) => void,
): Promise<void> {
  if (!response.body || !response.headers.get('Content-Type')?.startsWith('text/event-stream')) {
    throw new Error('Flux d’événements illisible')
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let silence: number | undefined
  const watch = () => {
    window.clearTimeout(silence)
    silence = window.setTimeout(() => void reader.cancel().catch(() => undefined), SILENCE_MS)
  }
  try {
    for (;;) {
      watch()
      const { done, value } = await reader.read()
      if (done) return
      buffer += decoder.decode(value, { stream: true })
      const blocks = buffer.split('\n\n')
      buffer = blocks.pop() ?? ''
      for (const block of blocks) {
        const event = parse(block)
        if (event) onEvent(event)
      }
    }
  } finally {
    window.clearTimeout(silence)
  }
}
