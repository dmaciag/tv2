export const DEFAULT_SIMILARITY = 60

export function passesSimilarity(score: number | undefined, cutoff: number) {
  return score !== undefined && Number.isFinite(score) && score >= cutoff
}
