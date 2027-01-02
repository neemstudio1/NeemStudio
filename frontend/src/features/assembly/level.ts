/** Volume d'une vidéo ou d'un son de la page. Une balise s'arrête à 100 % : au-delà, le son passe par
 *  un amplificateur du navigateur. */
let context: AudioContext | undefined
const gains = new WeakMap<HTMLMediaElement, GainNode>()

/** `level` : 1 pour le volume normal. */
export function setLevel(element: HTMLMediaElement, level: number) {
  let gain = gains.get(element)
  if (!gain && level > 1 && typeof AudioContext !== 'undefined') {
    context ??= new AudioContext()
    gain = context.createGain()
    context.createMediaElementSource(element).connect(gain).connect(context.destination)
    // Une fois branchée, une balise ne s'entend plus que par l'amplificateur.
    gains.set(element, gain)
  }
  if (gain) gain.gain.value = level
  element.volume = gain ? 1 : Math.min(level, 1)
}

/** À appeler au clic sur Lecture : le navigateur garde l'amplificateur éteint jusque-là. */
export function wakeSound() {
  if (context?.state === 'suspended') void context.resume()
}
