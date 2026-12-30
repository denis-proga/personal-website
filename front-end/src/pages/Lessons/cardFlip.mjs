// The motion of one turned card, sampled into plain keyframes. Every moving
// layer is read from the same moment, so shadow, light and paper never drift.
export const FLIP_MS = 1050;
export const DRAG_SHARE = .62;

const STEPS = 60;
const TURN_END = .74;
const clamp = (n, min = 0, max = 1) => Math.min(max, Math.max(min, n));
const inOut = t => t < .5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2;
const r = n => Math.round(n * 1000) / 1000 || 0;

export function flipPose(t, side = 1) {
  const p = clamp(t);
  // Half a turn, then a small damped swing before the card lies flat.
  const rest = clamp((p - TURN_END) / (1 - TURN_END));
  const swing = p <= TURN_END ? 0 : Math.sin(rest * Math.PI * 2) * 5.5 * (1 - rest) ** 2;
  const angle = 180 * inOut(clamp(p / TURN_END)) + swing;
  const air = Math.sin(Math.PI * clamp(p / (TURN_END + .08))) ** 1.15;
  const edge = Math.abs(Math.sin(angle * Math.PI / 180));
  const press = p <= TURN_END ? 0 : Math.sin(rest * Math.PI) * (1 - rest);
  return {
    angle: side * angle, lift: 74 * air, rise: -12 * air,
    tilt: 7 * air, roll: side * -2.6 * air, edge, press, air,
  };
}

// `base` is the side that lies up now: 0 for the front, 180 for the back.
export function flipFrames(side = 1, base = 0) {
  const frames = { card: [], shadow: [], under: [], deep: [], shade: [], oldLight: [], newLight: [] };
  for (let i = 0; i <= STEPS; i++) {
    const offset = i / STEPS;
    const s = flipPose(offset, side);
    const turned = clamp(Math.abs(s.angle) / 180);
    frames.card.push({ offset, transform:
      `translate3d(0,${r(s.rise)}px,${r(s.lift)}px) rotateX(${r(s.tilt)}deg) rotateZ(${r(s.roll)}deg) rotateY(${r(base + s.angle)}deg)` });
    // The shadow narrows with the card and softens while it is in the air.
    frames.shadow.push({ offset, opacity: r(.4 * clamp(s.air * 2.4)),
      transform: `translate3d(0,${r(6 + 26 * s.air)}px,0) scale(${r(1 - .62 * s.edge)},${r(1 - .05 * s.air)})` });
    frames.under.push({ offset, transform: `translate3d(${r(2.4 * s.press)}px,${r(3.4 * s.press)}px,0)` });
    frames.deep.push({ offset, transform: `translate3d(${r(1.1 * s.press)}px,${r(1.7 * s.press)}px,0)` });
    frames.shade.push({ offset, opacity: r(.34 * s.edge) });
    // A soft band of light crosses the side that faces the visitor.
    frames.oldLight.push({ offset, opacity: r(.75 * Math.sin(Math.PI * clamp(turned * 2))),
      transform: `translate3d(${r(side * (-90 + 360 * turned))}%,0,0)` });
    frames.newLight.push({ offset, opacity: r(.75 * Math.sin(Math.PI * clamp(turned * 2 - 1))),
      transform: `translate3d(${r(side * (90 - 360 * (turned - .5)))}%,0,0)` });
  }
  return frames;
}
