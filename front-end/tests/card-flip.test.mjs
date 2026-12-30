import test from 'node:test';
import assert from 'node:assert/strict';
import { flipFrames, flipPose } from '../src/pages/Lessons/cardFlip.mjs';

test('a card starts and ends flat, exactly half a turn apart', () => {
  for (const side of [1, -1]) {
    const from = flipPose(0, side), to = flipPose(1, side);
    assert.equal(Math.abs(from.angle), 0);
    assert.ok(Math.abs(to.angle - side * 180) < 1e-9);
    for (const pose of [from, to]) for (const key of ['lift', 'rise', 'tilt', 'roll', 'air', 'press'])
      assert.ok(Math.abs(pose[key]) < 1e-6, key);
  }
});

test('all layers share one timeline and leave no trace at either end', () => {
  const frames = flipFrames(1, 180);
  for (const list of Object.values(frames)) {
    assert.equal(list.length, frames.card.length);
    assert.equal(list[0].offset, 0);
    assert.equal(list.at(-1).offset, 1);
    if ('opacity' in list[0]) assert.deepEqual([list[0].opacity, list.at(-1).opacity], [0, 0]);
  }
  assert.match(frames.card[0].transform, /rotateY\(180deg\)$/);
  assert.match(frames.card.at(-1).transform, /rotateY\(360deg\)$/);
});
