import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { DRAG_SHARE, FLIP_MS, flipFrames } from './cardFlip.mjs';
import es from './card-es.webp';
import en from './card-en.webp';
import uk from './card-uk.webp';
import ru from './card-ru.webp';
import de from './card-de.webp';

const images = { es, en, uk, ru, de };
export const CARDS = Object.keys(images);
const ready = new Map();

function prepare(card) {
  if (!ready.has(card)) {
    const image = new Image();
    image.src = images[card];
    ready.set(card, image.decode().catch(() => { ready.delete(card); }));
  }
  return ready.get(card);
}
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
const step = (card, by) => CARDS[(CARDS.indexOf(card) + by + CARDS.length) % CARDS.length];

// `card` is what should lie on top. The deck turns to it by itself; a click,
// a swipe or an arrow key asks the page for another one through onChange.
export default function CardDeck({ card, onChange, still, names }) {
  const { t } = useTranslation();
  // One sheet with two sides. `up` is the visible side; the next picture is
  // always put on the hidden one, so nothing on screen is ever replaced.
  const [sheet, setSheet] = useState({ sides: [card, null], up: 0 });
  const parts = useRef({});
  const run = useRef(null);
  const drag = useRef(null);
  const wanted = useRef(card);
  const direction = useRef(1);
  const latest = useRef(sheet);
  const alive = useRef(true);
  const top = sheet.sides[sheet.up];
  const part = name => node => { parts.current[name] = node; };
  const visible = () => latest.current.sides[latest.current.up];

  function lay(next) { latest.current = next; setSheet(next); }
  function stop() {
    run.current?.animations.forEach(a => a.cancel());
    run.current = null;
  }

  function begin(next, side, paused) {
    const { sides, up } = latest.current;
    const hidden = 1 - up;
    lay({ up, sides: sides.map((s, i) => i === hidden ? next : s) });
    const { shade, oldLight, newLight, ...rest } = flipFrames(side, up * 180);
    const moving = { ...rest, shade0: shade, shade1: shade, ['light' + up]: oldLight, ['light' + hidden]: newLight };
    const animations = Object.entries(moving).map(([name, frames]) =>
      parts.current[name].animate(frames, { duration: FLIP_MS, fill: 'both' }));
    if (paused) animations.forEach(a => a.pause());
    const current = { animations, next };
    run.current = current;
    animations[0].onfinish = () => {
      if (run.current !== current || !alive.current) return;
      if (!current.reverse) {
        parts.current.card.style.transform = `rotateY(${hidden * 180}deg)`;
        lay({ ...latest.current, up: hidden });
      }
      stop();
      go();
    };
  }

  function replace(next) {
    const { sides, up } = latest.current;
    lay({ up, sides: sides.map((s, i) => i === up ? next : s) });
  }

  async function go() {
    const next = wanted.current;
    if (run.current) {
      // Impatient clicks: finish this turn quickly, then take the next one.
      if (run.current.next !== next) run.current.animations.forEach(a => a.updatePlaybackRate(2.2));
      return;
    }
    if (next === visible() || drag.current?.moved) return;
    await prepare(next);
    if (!alive.current || run.current || wanted.current !== next || drag.current?.moved) return;
    if (calm()) { replace(next); return; }
    begin(next, direction.current);
  }

  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; stop(); };
  }, []);

  useEffect(() => {
    wanted.current = card;
    // Until the visitor chooses something the picture just follows the page.
    if (still && !run.current) replace(card);
    else go();
  }, [card, still]);

  useEffect(() => {
    // The other pictures wait until the page itself is loaded.
    let timer;
    const load = () => { timer = setTimeout(() => CARDS.forEach(prepare), 900); };
    if (document.readyState === 'complete') load();
    else addEventListener('load', load, { once: true });
    return () => { clearTimeout(timer); removeEventListener('load', load); };
  }, []);

  function turn(by, side) {
    direction.current = side;
    onChange(step(wanted.current, by));
  }

  function show(next) {
    if (next === wanted.current) return;
    direction.current = CARDS.indexOf(next) > CARDS.indexOf(wanted.current) ? 1 : -1;
    onChange(next);
  }

  function lean(event) {
    const box = event.currentTarget.getBoundingClientRect();
    const x = (event.clientX - box.left) / box.width - .5;
    const y = (event.clientY - box.top) / box.height - .5;
    parts.current.lean.style.setProperty('--lean-x', (-y * 7).toFixed(2) + 'deg');
    parts.current.lean.style.setProperty('--lean-y', (x * 9).toFixed(2) + 'deg');
  }
  function settle() {
    parts.current.lean.style.removeProperty('--lean-x');
    parts.current.lean.style.removeProperty('--lean-y');
  }

  function down(event) {
    if (event.button) return;
    drag.current = { id: event.pointerId, x: event.clientX, width: event.currentTarget.clientWidth, moved: false };
  }
  function move(event) {
    if (event.pointerType === 'mouse' && !drag.current?.moved && !calm()) lean(event);
    const held = drag.current;
    if (!held || held.id !== event.pointerId) return;
    const dx = event.clientX - held.x;
    if (!held.moved) {
      if (Math.abs(dx) < 9 || run.current || calm()) return;
      held.moved = true;
      held.side = Math.sign(dx);
      const next = step(visible(), dx < 0 ? 1 : -1);
      event.currentTarget.setPointerCapture(event.pointerId);
      settle();
      prepare(next);
      begin(next, held.side, true);
    }
    // The card follows the finger exactly.
    held.share = Math.min(1, Math.max(0, (dx * held.side - 9) / (held.width * .72)));
    run.current?.animations.forEach(a => { a.currentTime = held.share * DRAG_SHARE * FLIP_MS; });
  }
  function release(event) {
    const held = drag.current;
    if (!held || held.id !== event.pointerId) return;
    drag.current = held.moved ? { done: true } : null;
    if (!held.moved || !run.current) return;
    if (held.share > .24 && event.type === 'pointerup') {
      wanted.current = run.current.next;
      run.current.animations.forEach(a => a.play());
      onChange(run.current.next);
    } else if (held.share > 0) {
      run.current.reverse = true;
      run.current.animations.forEach(a => { a.updatePlaybackRate(-1.3); a.play(); });
    } else stop();
  }
  function click(event) {
    // The browser also reports a click at the end of a swipe.
    if (drag.current?.done && event.detail) { drag.current = null; return; }
    drag.current = null;
    const box = event.currentTarget.getBoundingClientRect();
    // The pressed half goes away from the visitor; the keyboard has no half.
    turn(1, event.detail && event.clientX < box.left + box.width / 2 ? -1 : 1);
  }
  function key(event) {
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return;
    event.preventDefault();
    const by = event.key === 'ArrowRight' ? 1 : -1;
    turn(by, by);
  }

  const face = i => <span className="deck-face">
    {sheet.sides[i] && <img src={images[sheet.sides[i]]} alt="" width="1380" height="920" draggable="false" />}
    <span className="deck-shade" ref={part('shade' + i)} />
    <span className="deck-light" ref={part('light' + i)} />
  </span>;

  return <figure className="lesson-deck">
    <button type="button" className="deck-scene" aria-label={t('lessons.nextCard')} data-card={top}
      onClick={click} onKeyDown={key} onPointerDown={down} onPointerMove={move}
      onPointerUp={release} onPointerCancel={release} onPointerLeave={settle}>
      <span className="deck-paper deck-paper--deep" ref={part('deep')} />
      <span className="deck-paper" ref={part('under')} />
      <span className="deck-shadow" ref={part('shadow')} />
      <span className="deck-lean" ref={part('lean')}>
        <span className="deck-card" ref={part('card')}>
          {[-2, -1, 0, 1, 2].map(z => <span key={z} className="deck-edge" style={{ transform: `translateZ(${z}px)` }} />)}
          {face(0)}
          {face(1)}
        </span>
      </span>
    </button>
    <figcaption>{CARDS.map(c => <button key={c} type="button" aria-label={names(c)} aria-current={c === card || undefined}
      onClick={() => show(c)}><span /></button>)}</figcaption>
  </figure>;
}
