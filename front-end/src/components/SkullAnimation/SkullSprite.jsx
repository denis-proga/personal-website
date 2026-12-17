import { useState } from 'react';

export default function SkullSprite() {
  const [pose, setPose] = useState(null);
  const [glowing, setGlowing] = useState(false);

  function followPointer(event) {
    const bounds = event.currentTarget.getBoundingClientRect();
    const fraction = Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width));
    setPose(Math.round(fraction * 16));
  }

  return (
    <div className="skull-animation">
      <button type="button" className={'skull-sprite' + (glowing ? ' skull-sprite--lit' : '')}
        aria-label="💀 🔥" onPointerMove={followPointer} onPointerLeave={() => setPose(null)}
        onClick={() => setGlowing(true)} onAnimationEnd={() => setGlowing(false)}>
        <span style={pose === null ? undefined : {
          animation: 'none', backgroundPositionX: (pose / 16 * 100) + '%',
        }} />
      </button>
    </div>
  );
}
