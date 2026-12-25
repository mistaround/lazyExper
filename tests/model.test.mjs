import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { parseTree, ancestry, diff, layoutForest } from '../ui/tree/model.mjs'

const fixture = () =>
  JSON.parse(readFileSync(new URL('../examples/tree.json', import.meta.url)))
test('weight sources do not change the primary ancestry', () => {
  const { index } = parseTree(fixture())
  assert.deepEqual(ancestry(index, 'E4'), ['E1', 'E2', 'E4'])
  assert.deepEqual(ancestry(index, 'E3'), ['E1', 'E3'])
  assert.deepEqual(diff(index.get('E2').config, index.get('E4').config), [
    ['augment', false, true],
  ])
})
test('added and removed keys preserve false and zero', () => {
  assert.deepEqual(diff({ x: 0 }, { y: false }), [
    ['x', 0, undefined],
    ['y', undefined, false],
  ])
})
for (const [id, reason] of [
  ['E4', /环/],
  ['missing', /缺失/],
]) {
  test('reject invalid root parent ' + id, () => {
    const response = fixture()
    response.data.nodes[0].parent_id = id
    assert.throws(() => parseTree(response), reason)
  })
}

import { planSweep, simulate, report } from '../ui/tree/simulation.mjs'
test('simulator branches without execution and preserves failed attempts', () => {
  const tree = parseTree(fixture())
  const base = tree.index.get('E4')
  assert.throws(() => planSweep(tree, base, '0.2,0.2'))
  const [child] = planSweep(tree, base, '1e-4,1e-5')
  assert.equal(child.parent_id, 'E4')
  assert.deepEqual(child.runs, [])
  const result = simulate(simulate(child, true), false)
  assert.deepEqual(
    result.runs.map((r) => r.exit_code),
    [1, 0],
  )
  assert.match(report(result, ancestry(tree.index, 'E4')), /E5-R2/)
  assert.equal(
    simulate({ ...base, runs: [] }, false).runs[0].accuracy,
    base.runs.at(-1).accuracy,
  )
})

test('each baseline sits over its own descendants, even after reparenting', () => {
  const { coords } = layoutForest([
    { id: 'child', parent_id: 'a' },
    { id: 'b' },
    { id: 'a' },
    { id: 'other', parent_id: 'a' },
  ])
  assert.equal(
    coords.get('a')[0],
    (coords.get('child')[0] + coords.get('other')[0]) / 2,
  )
  assert.ok(coords.get('b')[0] < coords.get('child')[0])
})
