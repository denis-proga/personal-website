// One continuous, twice-differentiable camera path instead of two joined
// phases. Time is shared by the camera, perspective, and blackout.
export const INTRO_DURATION_MS = 2400;
export const MAX_FRAME_STEP_MS = 40;

const clamp = x => Math.min(1, Math.max(0, x));
const smootherstep = x => {
  const p = clamp(x);
  return p * p * p * (p * (p * 6 - 15) + 10);
};

export function advanceIntroTime(elapsed, frameDelta) {
  // Don't teleport the camera after a long browser/GPU stall. At normal
  // 25–120 FPS this is real elapsed time; a dropped frame stretches the intro
  // slightly instead of advancing the camera several hundred milliseconds.
  return Math.min(INTRO_DURATION_MS, elapsed + Math.min(MAX_FRAME_STEP_MS, Math.max(0, frameDelta)));
}

export function introPose(elapsed) {
  const t = clamp(elapsed / INTRO_DURATION_MS);
  const approach = smootherstep(t * t);
  const z = 6.5 - 6.9 * approach;
  const fov = 50 + 65 * smootherstep((1.8 - z) / 2.2);
  // Complete the blackout before the camera reaches the screen's near
  // clipping plane (screen z=.13, camera near=.1).
  const blackout = smootherstep((3.35 - z) / (3.35 - 0.5));
  return { z, fov, blackout };
}

// The existing radial blackout has opacity min(1, blackout * 1.3) and
// scale blackout * 4. At this threshold its solid black core already covers
// the whole viewport (including portrait screens). No invisible flight tail.
export const BLACKOUT_OPACITY_MULTIPLIER = 1.3;

export function introFullyCovered(pose) {
  return pose.blackout * BLACKOUT_OPACITY_MULTIPLIER >= 1;
}

// RAF cadence is a measurement of the actual browser, not a guess based on
// device type or monitor specification. Ignore single long pauses.
export function medianFrameInterval(samples) {
  const values = samples.filter(ms => Number.isFinite(ms) && ms > 0).sort((a, b) => a - b);
  if (!values.length) return 1000 / 60;
  const mid = Math.floor(values.length / 2);
  return values.length % 2 ? values[mid] : (values[mid - 1] + values[mid]) / 2;
}

export function nextIntroPixelBudget(current, minimum, displayMs, renderMs) {
  // Try for the measured refresh cadence (90/120/144 included), but aim for
  // at least ~30 FPS when the idle browser itself is running slowly.
  const target = Math.min(1000 / 30, Math.max(1000 / 240, displayMs));
  const tolerance = Math.max(target * 1.3, target + 2);
  if (renderMs <= tolerance || current <= minimum) return current;
  const scale = Math.max(0.45, Math.min(0.8, target / renderMs));
  return Math.max(minimum, Math.floor(current * scale));
}
