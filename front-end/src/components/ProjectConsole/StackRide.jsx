import { stackIconKey } from '../../utils/stackIcon.js';
import { useLayoutEffect, useRef, useState } from 'react';
import './StackRide.css';

// Кружочки стека «катаются на американских горках» по невидимой дорожке до
// конца, а потом плавно возвращаются на свои места и превращаются в плашки.
// Самой дорожки на экране нет: видно только движение.
export const RIDE = { gap: 110, d1: 1700, hold: 80, d2: 900 };
export const rideDuration = (n) => Math.max(0, n - 1) * RIDE.gap + RIDE.d1 + RIDE.hold + RIDE.d2;

const easeInOutCubic = (p) => (p < 0.5 ? 4 * p * p * p : 1 - ((-2 * p + 2) ** 3) / 2);
const easeOutCubic = (p) => 1 - (1 - p) ** 3;

// Дорожка (невидимая): прямая, петля «мёртвая петля» посередине, прямая до конца.
// Петля — призматическая циклоида x = kθ + d·sinθ, y = −d(1 − cosθ): при d > k
// кривая на время идёт назад, то есть образует настоящую петлю.
function buildTrack(width, y0) {
  const R = Math.max(24, Math.min(40, width / 9));
  const d = R;
  const k = R * 0.5;
  const loopW = 2 * Math.PI * k;
  const xs = width / 2 - loopW / 2;

  const pts = [[0, y0], [xs, y0]];
  const steps = 72;
  for (let i = 1; i <= steps; i += 1) {
    const th = (i / steps) * 2 * Math.PI;
    pts.push([xs + k * th + d * Math.sin(th), y0 - d * (1 - Math.cos(th))]);
  }
  pts.push([width, y0]);

  const cum = [0];
  for (let i = 1; i < pts.length; i += 1) {
    cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  }
  const total = cum[cum.length - 1];

  const at = (s) => {
    const target = Math.max(0, Math.min(total, s));
    let i = 1;
    while (i < cum.length - 1 && cum[i] < target) i += 1;
    const seg = cum[i] - cum[i - 1] || 1;
    const u = (target - cum[i - 1]) / seg;
    return { x: pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * u, y: pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * u };
  };

  return { pts, total, at, d };
}

const bezier = (p0, p1, p2, p3, t) => {
  const u = 1 - t;
  return {
    x: u * u * u * p0.x + 3 * u * u * t * p1.x + 3 * u * t * t * p2.x + t * t * t * p3.x,
    y: u * u * u * p0.y + 3 * u * u * t * p1.y + 3 * u * t * t * p2.y + t * t * t * p3.y,
  };
};

// Плашка стека (иконка + название). Дальше она же служит и «шариком»
function Chip({ item, className, style, innerRef }) {
  return (
    <li ref={innerRef} className={className} style={style}>
      {/* Название рядом, поэтому alt пустой; ключ в data-icon нужен CSS, чтобы
          вывернуть тёмные логотипы на тёмной теме */}
      <img
        src={item.icon}
        alt=""
        width="22"
        height="22"
        data-icon={stackIconKey(item.name)}
        crossOrigin="anonymous"
      />
      <span>{item.name}</span>
    </li>
  );
}

export default function StackRide({ stack, instant, reduced }) {
  const skip = instant || reduced;
  const [phase, setPhase] = useState(skip ? 'done' : 'ride');
  const hostRef = useRef(null);
  const chipRefs = useRef([]);
  const ballRefs = useRef([]);

  useLayoutEffect(() => {
    if (phase !== 'ride') return undefined;
    const host = hostRef.current;
    const chips = chipRefs.current.slice(0, stack.length);
    if (!host || chips.some((c) => !c)) return undefined;

    // Меряем итоговые места плашек, пока они лежат на своих местах (скрытые)
    const W = host.clientWidth;
    const H = host.offsetHeight;
    const h = chips[0].offsetHeight;
    const w0 = h; // кружок: ширина равна высоте
    const y0 = Math.max(h / 2, H / 2);
    const track = buildTrack(W, y0);
    const L = track.total;

    // Петля рисуется ВВЕРХ от дорожки, а там — описание. Чтобы не залезать на
    // него, блок на время поездки получает собственное пустое место над рядом
    // плашек (ровно под петлю). Когда кружки возвращаются, это место плавно
    // схлопывается, и плашки спокойно садятся на итоговые позиции. Шарики —
    // потомки этого же блока, поэтому едут вместе с ним и не отрываются.
    const room = Math.ceil(Math.max(0, 2 * track.d - y0 + h / 2 + 14));
    host.style.transition = 'none';
    host.style.marginTop = `${room}px`;
    void host.offsetHeight; // зафиксировать стартовое значение без анимации
    host.style.transition = `margin-top ${RIDE.d2}ms cubic-bezier(0.45, 0, 0.2, 1)`;
    const collapseTimer = setTimeout(() => {
      host.style.marginTop = '0px';
    }, (stack.length - 1) * RIDE.gap + RIDE.d1);
    const total = RIDE.d1 + RIDE.hold + RIDE.d2;
    const end = { x: W - w0 / 2, y: y0 };
    const anims = [];

    chips.forEach((chip, i) => {
      const ball = ballRefs.current[i];
      if (!ball) return;
      const wF = chip.offsetWidth;
      const F = { x: chip.offsetLeft + wF / 2, y: chip.offsetTop + h / 2 };
      const dx = end.x - F.x;
      const c1 = { x: end.x - dx * 0.4, y: y0 };
      const c2 = { x: F.x + dx * 0.2, y: F.y };

      const frames = [];
      // Выезд: по дорожке, медленно → быстро (через петлю) → медленно
      const n1 = 70;
      for (let f = 0; f <= n1; f += 1) {
        const u = f / n1;
        const p = track.at(L * easeInOutCubic(u));
        const cx = Math.min(p.x, end.x);
        frames.push({
          offset: (u * RIDE.d1) / total,
          transform: `translate(${cx - w0 / 2}px, ${p.y - h / 2}px)`,
          width: `${w0}px`,
          opacity: f === 0 ? 0 : 1,
        });
      }
      frames.push({
        offset: (RIDE.d1 + RIDE.hold) / total,
        transform: `translate(${end.x - w0 / 2}px, ${end.y - h / 2}px)`,
        width: `${w0}px`,
        opacity: 1,
      });
      // Возврат: с конца дорожки на своё место, кружок растёт в плашку
      const n2 = 40;
      for (let f = 1; f <= n2; f += 1) {
        const u = f / n2;
        const c = bezier(end, c1, c2, F, easeOutCubic(u));
        const w = w0 + (wF - w0) * easeInOutCubic(u);
        frames.push({
          offset: (RIDE.d1 + RIDE.hold + u * RIDE.d2) / total,
          transform: `translate(${c.x - w / 2}px, ${c.y - h / 2}px)`,
          width: `${w}px`,
          opacity: 1,
        });
      }

      anims.push(
        ball.animate(frames, { duration: total, delay: i * RIDE.gap, easing: 'linear', fill: 'both' }),
      );
    });

    // Когда последний шарик доехал, настоящие плашки встают на место, а
    // шарики исчезают. Плашки включаем прямо здесь, не дожидаясь перерисовки React:
    // шарик и плашка совпадают пиксель в пиксель, и смены кадра незаметно.
    let cancelled = false;
    Promise.all(anims.map((a) => a.finished))
      .then(() => {
        if (cancelled) return;
        chips.forEach((c) => {
          c.style.visibility = 'visible';
        });
        // К этому моменту место над рядом уже схлопнулось: просто убираем
        // inline-стили, итог тот же (margin-top: 0)
        host.style.marginTop = '';
        host.style.transition = '';
        setPhase('done');
      })
      .catch(() => {});

    return () => {
      cancelled = true;
      clearTimeout(collapseTimer);
      anims.forEach((a) => a.cancel());
      host.style.marginTop = '';
      host.style.transition = '';
    };
  }, [phase, stack.length]);

  const riding = phase === 'ride';
  return (
    <ul ref={hostRef} className="pcon__stack pcon__stack--ride">
      {stack.map((s, i) => (
        <Chip
          key={s.id}
          item={s}
          className={`pcon__chip${riding ? ' pcon__chip--wait' : ''}`}
          innerRef={(el) => {
            chipRefs.current[i] = el;
          }}
        />
      ))}
      {riding && (
        <>
          {stack.map((s, i) => (
            <Chip
              key={`ball-${s.id}`}
              item={s}
              className="pcon__chip pcon-ball"
              innerRef={(el) => {
                ballRefs.current[i] = el;
              }}
              style={{ opacity: 0 }}
            />
          ))}
        </>
      )}
    </ul>
  );
}
