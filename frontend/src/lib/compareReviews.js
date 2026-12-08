/**
 * Compare findings from an older review and a newer review.
 *
 * Matching rule (ignores finding IDs, which are not stable across runs):
 * Two findings match one-to-one if and only if:
 *   1. category is identical, AND
 *   2. normalized titles are equal OR their word Jaccard similarity is >= 0.6, AND
 *   3. their line ranges are within 3 lines of each other (or both are file-level).
 */

const LINE_PROXIMITY_TOLERANCE = 3
const TITLE_OVERLAP_THRESHOLD = 0.6

function normalizeTitle(title) {
  return String(title || '')
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

function titleWords(normalized) {
  if (!normalized) {
    return new Set()
  }
  return new Set(normalized.split(' ').filter(Boolean))
}

function titlesMatch(titleA, titleB) {
  const normA = normalizeTitle(titleA)
  const normB = normalizeTitle(titleB)
  if (!normA || !normB) {
    return false
  }
  if (normA === normB) {
    return true
  }
  const wordsA = titleWords(normA)
  const wordsB = titleWords(normB)
  let intersection = 0
  for (const w of wordsA) {
    if (wordsB.has(w)) {
      intersection += 1
    }
  }
  const union = wordsA.size + wordsB.size - intersection
  if (union === 0) {
    return false
  }
  return intersection / union >= TITLE_OVERLAP_THRESHOLD
}

function linesWithinTolerance(findingA, findingB) {
  const startA = findingA?.line_start
  const startB = findingB?.line_start
  if (startA == null && startB == null) {
    return true
  }
  if (startA == null || startB == null) {
    return false
  }
  const endA = findingA?.line_end ?? startA
  const endB = findingB?.line_end ?? startB
  return (
    startA <= endB + LINE_PROXIMITY_TOLERANCE &&
    endA >= startB - LINE_PROXIMITY_TOLERANCE
  )
}

export function findingsMatch(olderFinding, newerFinding) {
  if (!olderFinding || !newerFinding) {
    return false
  }
  if (
    String(olderFinding.category || '').toLowerCase() !==
    String(newerFinding.category || '').toLowerCase()
  ) {
    return false
  }
  if (!titlesMatch(olderFinding.title, newerFinding.title)) {
    return false
  }
  return linesWithinTolerance(olderFinding, newerFinding)
}

export function compareReviews(olderFindings = [], newerFindings = []) {
  const olderList = Array.isArray(olderFindings) ? olderFindings : []
  const newerList = Array.isArray(newerFindings) ? newerFindings : []

  const matchedNewerIndices = new Set()
  const unchanged = []
  const resolved = []

  for (const older of olderList) {
    let matchedIdx = -1
    for (let i = 0; i < newerList.length; i += 1) {
      if (matchedNewerIndices.has(i)) {
        continue
      }
      if (findingsMatch(older, newerList[i])) {
        matchedIdx = i
        break
      }
    }
    if (matchedIdx !== -1) {
      matchedNewerIndices.add(matchedIdx)
      unchanged.push({ older, newer: newerList[matchedIdx] })
    } else {
      resolved.push(older)
    }
  }

  const added = newerList.filter((_, idx) => !matchedNewerIndices.has(idx))

  return { added, resolved, unchanged }
}
