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
