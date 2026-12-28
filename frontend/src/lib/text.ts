/** Minuscules, sans accents : « Bénin » se trouve en tapant « benin ». */
export function plain(text: string): string {
  return text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()
}
