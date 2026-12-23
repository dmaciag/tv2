import { test } from 'node:test'
import assert from 'node:assert/strict'
import { DEFAULT_SIMILARITY, passesSimilarity } from '../src/components/ratioMatchFilter.ts'

test('default is inclusive and uses the unrounded score', () => {
  assert.equal(DEFAULT_SIMILARITY, 60)
  assert.ok(passesSimilarity(60, DEFAULT_SIMILARITY))
  assert.ok(!passesSimilarity(59.999, DEFAULT_SIMILARITY))
  assert.ok(!passesSimilarity(undefined, 0))
  assert.ok(!passesSimilarity(NaN, 0))
})

test('changing the cutoff preserves candidates and can restore them', () => {
  const scores = [0, 59, 60, 75, 100]
  const visible = cutoff => scores.filter(score => passesSimilarity(score, cutoff))
  assert.deepEqual(visible(100), [100])
  assert.deepEqual(visible(75), [75, 100])
  assert.deepEqual(visible(0), scores)
})
