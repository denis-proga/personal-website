import test from 'node:test';
import assert from 'node:assert/strict';
import { INTRO_DURATION_MS, MAX_FRAME_STEP_MS, advanceIntroTime, introPose, introFullyCovered, medianFrameInterval, nextIntroPixelBudget } from '../src/components/IntroAnimation/introMotion.mjs';

test('camera timeline stays independent of the display refresh rate', () => {
  for (const fps of [25, 30, 60, 90, 120, 144, 165, 240]) {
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

test('the first fully black frame ends the visible flight at any refresh rate', () => {
  let cutoff = 0;
  while (!introFullyCovered(introPose(cutoff))) cutoff++;
  assert.equal(cutoff, 1899);
  // Retain every visible camera sample, but stop the invisible 501 ms tail.
  for (const fps of [25, 30, 60, 90, 120, 144, 165, 240]) {
    const delta = 1000 / fps;
    let elapsed = 0;
    while (!introFullyCovered(introPose(elapsed))) elapsed = advanceIntroTime(elapsed, delta);
    assert.ok(elapsed >= cutoff - 1 && elapsed <= cutoff + delta);
  }
  assert.equal(introFullyCovered(introPose(cutoff - 1)), false);
  assert.equal(introFullyCovered(introPose(cutoff)), true);
});
test('preflight uses measured refresh cadence, not a hardcoded 60 FPS', () => {
  assert.equal(medianFrameInterval([16.7,16.7,16.7,320]),16.7);
  for (const hz of [30,60,90,120,144,165,240]) {
    const interval = 1000 / hz;
    assert.equal(nextIntroPixelBudget(1500000,350000,interval,interval),1500000);
  }
  assert.ok(nextIntroPixelBudget(1500000,350000,1000/144,1000/60) < 1500000);
  assert.ok(nextIntroPixelBudget(1500000,350000,1000/60,1000/30) < 1500000);
  assert.equal(nextIntroPixelBudget(360000,350000,16.7,90),350000);
  assert.equal(nextIntroPixelBudget(350000,350000,16.7,90),350000);
  assert.ok(nextIntroPixelBudget(800000,180000,50,50) < 800000);
});
