import assert from 'node:assert/strict'
import test from 'node:test'

import { citationNumber, prepareAnswer, restoreAnswer } from '../../src/citations.ts'

test('plain answers pass through without citation markup', () => {
  const raw = '先看洗护标签，**不要**凭外观判断成分。'
  const prepared = prepareAnswer(raw)
  assert.equal(prepared.text, raw)
  assert.deepEqual(prepared.refs, [])
  assert.equal(restoreAnswer('<p>先看洗护标签</p>', prepared.refs), '<p>先看洗护标签</p>')
})

test('markers become numbered superscripts in first-appearance order', () => {
  const raw = '优先看护理标签[citation:care-label-priority]。棉的吸湿性[citation:fiber-cotton]，仍要核对标签[citation:care-label-priority]。'
  const sources = [
    { id: 'fiber-cotton', title: '棉纤维' },
    { id: 'care-label-priority', title: '洗护标签优先' },
    { id: 'unused', title: '未引用卡片' },
  ]
  const prepared = prepareAnswer(raw, sources)
  assert.deepEqual(prepared.refs.map(ref => [ref.number, ref.id]), [[1, 'care-label-priority'], [2, 'fiber-cotton']])
  assert.equal(prepared.text.includes('[citation:'), false)
  const restored = restoreAnswer('<p>' + prepared.text + '</p>', prepared.refs)
  assert.match(restored, /优先看护理标签<sup class="citation-ref" title="知识依据 · 洗护标签优先" data-citation-number="1">1<\/sup>/)
  assert.match(restored, /棉的吸湿性<sup class="citation-ref" title="知识依据 · 棉纤维" data-citation-number="2">2<\/sup>/)
  assert.equal(restored.includes('ZHIJIANCITATIONSLOT'), false)
  assert.equal(citationNumber(prepared.refs, 'fiber-cotton'), 2)
  assert.equal(citationNumber(prepared.refs, 'unused'), undefined)
})

test('unknown sources still render as a number without inventing a card title', () => {
  const prepared = prepareAnswer('说明[citation:not-retrieved]。', [{ id: 'other', title: '其他' }])
  const restored = restoreAnswer(prepared.text, prepared.refs)
  assert.match(restored, />1<\/sup>/)
  assert.match(restored, /本轮未附该知识卡/)
  assert.match(restored, /引用来源：not-retrieved/)
})

test('citation metadata is attribute-escaped and malformed empty markers are removed', () => {
  const prepared = prepareAnswer('甲[citation:   ]。乙[citation:<img src=x onerror=alert(1)>]。', [])
  assert.equal(prepared.text.includes('[citation:'), false)
  const restored = restoreAnswer(prepared.text, prepared.refs)
  assert.equal(restored.includes('<img'), false)
  assert.match(restored, /&lt;img src=x onerror=alert\(1\)&gt;/)
  assert.equal((restored.match(/<sup /g) ?? []).length, 1)
})

test('marker recognition is case-insensitive and trims surrounding spaces inside the marker', () => {
  const prepared = prepareAnswer('依据[Citation:  blend-label  ]。', [{ id: 'blend-label', title: '混纺标签' }])
  assert.deepEqual(prepared.refs, [{ number: 1, id: 'blend-label', title: '混纺标签' }])
  assert.match(restoreAnswer(prepared.text, prepared.refs), /data-citation-number="1">1<\/sup>/)
})

test('legacy bare source ids in older saved answers share appearance-order numbering', () => {
  const sources = [{ id: 'fiber-cotton', title: '棉纤维' }, { id: 'blend-label', title: '混纺标签' }]
  const prepared = prepareAnswer('先读成分[blend-label]，再谈棉[citation:fiber-cotton]，也可再看标签[blend-label]。', sources)
  assert.deepEqual(prepared.refs.map(ref => [ref.number, ref.id]), [[1, 'blend-label'], [2, 'fiber-cotton']])
  assert.equal(prepared.text.includes('[blend-label]'), false)
  assert.equal(restoreAnswer(prepared.text, prepared.refs).match(/<sup /g)?.length, 3)
})

test('unrelated bracketed text and bare ids from other turns remain untouched', () => {
  const sources = [{ id: 'blend-label', title: '混纺标签' }]
  const prepared = prepareAnswer('请看 [M] 码或 [备注]，也可以读 [fiber-cotton]。依据[blend-label]。', sources)
  assert.equal(prepared.text, '请看 [M] 码或 [备注]，也可以读 [fiber-cotton]。依据ZHIJIANCITATIONSLOT1END。')
  assert.deepEqual(prepared.refs, [{ number: 1, id: 'blend-label', title: '混纺标签' }])
})
