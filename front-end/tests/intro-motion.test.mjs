import test from 'node:test';
import assert from 'node:assert/strict';
import { INTRO_DURATION_MS, MAX_FRAME_STEP_MS, advanceIntroTime, introPose } from '../src/components/IntroAnimation/introMotion.mjs';

test('normal frame rates preserve the 2.4 second flight', () => {
  for (const fps of [25, 30, 60, 120]) {
    const delta = 1000 / fps;
    let elapsed = 0;
    for (let frame = 0; frame < INTRO_DURATION_MS / delta; frame++) {
      elapsed = advanceIntroTime(elapsed, delta);
    }
    assert.ok(Math.abs(elapsed - INTRO_DURATION_MS) < 1e-6);
  }
});
test('a 300–500 ms stall cannot jump hundreds of milliseconds ahead', () => {
  assert.equal(advanceIntroTime(1300, 300), 1300 + MAX_FRAME_STEP_MS);
  assert.equal(advanceIntroTime(1300, 500), 1300 + MAX_FRAME_STEP_MS);
  assert.equal(advanceIntroTime(1000, -10), 1000);
  assert.equal(advanceIntroTime(2399, 500), INTRO_DURATION_MS);
});
test('camera moves continuously, accelerates and decelerates without a phase seam', () => {
  assert.deepEqual(introPose(0), { z: 6.5, fov: 50, blackout: 0 });
  assert.ok(Math.abs(introPose(INTRO_DURATION_MS).z + 0.4) < 1e-8);
  assert.ok(Math.abs(introPose(INTRO_DURATION_MS).fov - 115) < 1e-8);
  assert.equal(introPose(INTRO_DURATION_MS).blackout, 1);
  let prev = introPose(0), prevSpeed = 0, maxSpeed = 0;
  for (let ms = 1; ms <= INTRO_DURATION_MS; ms++) {
    const pose = introPose(ms);
    const speed = prev.z - pose.z;
    assert.ok(speed >= -1e-10);
    assert.ok(pose.fov >= prev.fov - 1e-10);
    assert.ok(pose.blackout >= prev.blackout - 1e-10);
    // Difference in velocity from one millisecond to the next is tiny.
    assert.ok(Math.abs(speed - prevSpeed) < 0.0001);
    // Before camera near plane intersects the screen, blackout is complete.
    if (pose.z < 0.25) assert.equal(pose.blackout, 1);
    maxSpeed = Math.max(maxSpeed, speed);
    prev = pose;
    prevSpeed = speed;
  }
  assert.ok(maxSpeed > 0.001 && prevSpeed < 0.0001);
});
