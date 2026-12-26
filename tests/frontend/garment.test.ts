import test from 'node:test'
import assert from 'node:assert/strict'
import { GARMENT_LETTERS, garmentCode, normalizeGarment, parseGarmentEntry, samplesForGarment } from '../../src/garment.ts'

test('garment letters exclude easily-confused I and O', () => {
  assert.equal(GARMENT_LETTERS, 'ABCDEFGHJKLMNPQRSTUVWXYZ')
  assert.equal(GARMENT_LETTERS.includes('I'), false)
  assert.equal(GARMENT_LETTERS.includes('O'), false)
})

test('entry accepts one valid letter after trim and lowercasing', () => {
  assert.deepEqual(parseGarmentEntry(' a '), { gid: 'A', error: '' })
  assert.deepEqual(parseGarmentEntry('t'), { gid: 'T', error: '' })
  assert.equal(parseGarmentEntry('B').gid, 'B')
})

test('empty, style number, batch, multi-letter and excluded letters are refused', () => {
  for (const raw of ['', '   ', 'SH-101-A', '2026-W47', 'AB', '1', 'I', 'O', 'i', 'o', 'AI', '中']) {
    const parsed = parseGarmentEntry(raw)
    assert.equal(parsed.gid, '', raw)
    assert.notEqual(parsed.error, '', raw)
  }
})

test('sample list only includes the bound garment and requested view', () => {
  const samples = [
    { id: 'a-front', garment_id: 'A', view: 'front' },
    { id: 'a-back', garment_id: 'A', view: 'back' },
    { id: 'b-front', garment_id: 'B', view: 'front' },
    { id: 't-front', garment_id: 'T', view: 'front' },
    { id: 't-back', garment_id: 'T', view: 'back' },
    { id: 'x-blur-front', garment_id: 'X', view: 'front' },
    { id: 'x-back', garment_id: 'X', view: 'back' },
  ]
  assert.deepEqual(samplesForGarment(samples, 'A', 'front').map(s => s.id), ['a-front'])
  assert.deepEqual(samplesForGarment(samples, 'A', 'back').map(s => s.id), ['a-back'])
  assert.deepEqual(samplesForGarment(samples, 'B', 'back'), [])
  assert.deepEqual(samplesForGarment(samples, 'T', 'front').map(s => s.id), ['t-front'])
  assert.deepEqual(samplesForGarment(samples, 'Z', 'front'), [])
  assert.deepEqual(samplesForGarment(samples, '', 'front'), [])
  assert.deepEqual(samplesForGarment(samples, 'legacy-unbound', 'front'), [])
})

test('display code and legacy binding', () => {
  assert.equal(normalizeGarment(' c '), 'C')
  assert.equal(garmentCode('A'), 'SH-101-A')
  assert.equal(garmentCode('T'), 'SH-101-T')
  assert.equal(garmentCode('legacy-unbound'), null)
  assert.equal(garmentCode(''), null)
})
