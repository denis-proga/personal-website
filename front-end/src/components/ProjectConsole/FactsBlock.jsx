import { useEffect, useLayoutEffect, useRef } from 'react';
import { formatDuration } from '../ProjectCard/ProjectCard.jsx';
import './Facts.css';

// «Приборная панель» проекта: три плашки, которые включаются одна за другой.
//   время       — счётчик быстро накручивается с нуля до итоговых часов;
//   как делали  — шкала «человек / ИИ» заполняется до доли ИИ;
//   для кого    — имя заказчика набирается как в терминале.
const STEP = 170; // мс между включением соседних плашек
const COUNT_MS = 900;

// Доля ИИ по способу создания проекта, %
const AI_SHARE = { solo: 0, ai_half: 50, ai_full: 100 };

export function factCells(p) {
  const cells = [];
  if (p.status === 'in-progress' || p.total_hours) cells.push('time');
  if (p.made_with) cells.push('how');
  if (p.client_name) cells.push('client');
  return cells;
}

// Сколько длится вся анимация блока, мс
export const factsDuration = (p) => Math.max(0, factCells(p).length - 1) * STEP + 1150;

const easeOutCubic = (p) => 1 - (1 - p) ** 3;

// Часы «накручиваются» с нуля; формат берём тот же, что у карточки, поэтому
// на ходу видно, как растут и часы, и дни
function CountUp({ hours, ui, delay, skip }) {
  const ref = useRef(null);
  const final = formatDuration(hours, ui);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    if (skip) {
      el.textContent = final;
      return undefined;
    }
    el.textContent = formatDuration(0, ui);
    let raf = 0;
    const t0 = performance.now() + delay;
    const frame = (now) => {
      if (now < t0) {
        raf = requestAnimationFrame(frame);
        return;
      }
      const p = Math.min(1, (now - t0) / COUNT_MS);
      el.textContent = formatDuration(Math.round(hours * easeOutCubic(p)), ui);
      if (p < 1) raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(raf);
  }, [hours, ui, delay, skip, final]);

  return (
    <>
      <span className="pcon__sr">{final}</span>
      <span ref={ref} aria-hidden="true">
        {final}
      </span>
    </>
  );
}

// Имя заказчика «печатается» с мигающим курсором
function TypeText({ text, delay, skip }) {
  const ref = useRef(null);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    if (skip) {
      el.textContent = text;
      return undefined;
    }
    el.textContent = '';
    el.classList.add('pf-typing');
    const timers = [];
    const step = Math.max(28, Math.min(60, 800 / text.length));
    [...text].forEach((_, i) => {
      timers.push(
        setTimeout(() => {
          el.textContent = text.slice(0, i + 1);
        }, delay + 120 + i * step),
      );
    });
    timers.push(setTimeout(() => el.classList.remove('pf-typing'), delay + 120 + text.length * step + 500));
    return () => timers.forEach(clearTimeout);
  }, [text, delay, skip]);

  return (
    <>
      <span className="pcon__sr">{text}</span>
      <span ref={ref} aria-hidden="true">
        {text}
      </span>
    </>
  );
}

const icons = {
  time: (
    <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none">
      <circle cx="12" cy="12" r="8.5" stroke="currentColor" strokeWidth="2" />
      <path d="M12 7.5V12l3 2" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  ),
  how: (
    <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none">
      <path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3z" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
      <path d="M18.5 16l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7.7-2z" fill="currentColor" />
    </svg>
  ),
  client: (
    <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none">
      <circle cx="12" cy="8.5" r="3.5" stroke="currentColor" strokeWidth="2" />
      <path d="M5 20c.8-3.6 3.5-5.5 7-5.5s6.2 1.9 7 5.5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  ),
};

export default function FactsBlock({ project, t, ui, instant, reduced }) {
  const skip = instant || reduced;
  const cells = factCells(project);

  return (
    <ul className="pf">
      {cells.map((key, i) => {
        const delay = i * STEP;
        const style = { '--cd': `${delay}ms` };

        if (key === 'time') {
          return (
            <li key={key} className="pf-cell pf-cell--time" style={style}>
              {icons.time}
              {project.status === 'in-progress' ? (
                <>
                  <i className="pf-pulse" aria-hidden="true" />
                  <span>{t('projects.inProgress')}</span>
                </>
              ) : (
                <CountUp hours={project.total_hours} ui={ui} delay={delay} skip={skip} />
              )}
            </li>
          );
        }

        if (key === 'how') {
          const share = AI_SHARE[project.made_with] ?? 0;
          return (
            <li key={key} className="pf-cell pf-cell--how" style={style}>
              {icons.how}
              <span>{t(`projects.madeWith.${project.made_with}`)}</span>
              {/* Шкала: золото — человек, мята — ИИ. Заполняется слева направо */}
              <span className="pf-meter" style={{ '--ai': `${share}%` }} aria-hidden="true" />
            </li>
          );
        }

        return (
          <li key={key} className="pf-cell pf-cell--client" style={style}>
            {icons.client}
            <TypeText text={project.client_name} delay={delay} skip={skip} />
          </li>
        );
      })}
    </ul>
  );
}
