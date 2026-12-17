// Draw curved, gathered folds when the browser only provides Canvas 2D.
export function createCanvasFabric(canvas) {
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  let width, height;

  function resize(w, h) {
    const scale = Math.min(1, 960 / w);
    canvas.width = width = Math.max(1, Math.round(w * scale));
    canvas.height = height = Math.max(1, Math.round(h * scale));
  }

  function draw(frame) {
    ctx.clearRect(0, 0, width, height);
    if (!frame.opacity) return;
    const folds = canvas.clientWidth < 760 ? 8 : 13;
    for (const side of [0, 1]) {
      ctx.save();
      if (side) {
        ctx.translate(width, 0);
        ctx.scale(-1, 1);
      }
      for (let fold = 0; fold < folds; fold++) {
        const edge = (u, v) => {
          const weight = v * v * (3 - 2 * v);
          const phase = 14 * (frame.pull - frame.drag * weight) - 5.6 * v + 3 * u + side;
          const ripple = Math.sin(phase) + 0.33 * Math.sin(1.7 * phase + 8 * u);
          const span = 0.502 * (1 - frame.gather * (0.78 - 0.08 * weight));
          const billow = frame.lag * v * (0.062 * v + 0.026 * ripple);
          const crease = 0.005 * Math.sin(9 * u + 2.4 * v + side) * v;
          return width * (frame.offset + u * (span + billow + 0.32 * frame.drag * weight * frame.lag + crease));
        };
        const left = fold / folds, right = (fold + 1) / folds;
        // A separate gradient per band follows the changing width and tilt.
        for (let band = 0; band < 12; band++) {
          const v = band / 12, next = (band + 1) / 12;
          const x = edge(left, v), end = edge(right, v);
          const gradient = ctx.createLinearGradient(x, 0, end, 0);
          gradient.addColorStop(0, '#290a16');
          gradient.addColorStop(0.35, '#621830');
          gradient.addColorStop(0.53, '#882944');
          gradient.addColorStop(0.78, '#4d1025');
          gradient.addColorStop(1, '#290a16');
          ctx.fillStyle = gradient;
          ctx.beginPath();
          ctx.moveTo(x, v * height);
          ctx.lineTo(end + 1, v * height);
          ctx.lineTo(edge(right, next) + 1, next * height + 1);
          ctx.lineTo(edge(left, next), next * height + 1);
          ctx.closePath();
          ctx.fill();
        }
      }
      ctx.restore();
    }
  }

  return { resize, draw, dispose() {} };
}
