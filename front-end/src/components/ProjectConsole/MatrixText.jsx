import { useEffect, useMemo, useState } from 'react';
import './MatrixText.css';

// Каждая буква падает от FALL_MIN до FALL_MAX мс: быстро, но читаемо.
const FALL_MIN = 600;
const FALL_MAX = 1000;

// Окно случайности, мс. Волна идёт сверху вниз, а внутри окна старты соседних
// букв перемешаны случайно: не «буква за буквой» и не «все разом».
const WINDOW = 700;

// Общий темп дождя: 1 — как задумано, 1.3 — на треть медленнее, 0.8 — быстрее.
const PACE = 1;

// Дождём падает только НАЧАЛО описания, не больше RAIN_MAX знаков. Описание
// может быть на несколько экранов, и смотреть дождь на всю его длину никто не
// будет: он тянулся бы десятки секунд, а страница ехала бы вслед за ним. Начало
// (то, что видно сразу) падает, остальное мягко проявляется следом, а читать его
// пользователь начнёт сам. Поэтому длительность почти не зависит от длины.
const RAIN_MAX = 600;

// Где резать: на первой границе слова после RAIN_MAX, чтобы не рвать слово
function headLength(text) {
  if (text.length <= RAIN_MAX) return text.length;
  const cut = text.slice(RAIN_MAX).search(/\s/);
  return cut === -1 ? text.length : RAIN_MAX + cut;
}

// За сколько мс «волна» проходит по падающей части
const waveMs = (n) => Math.min(2000, Math.max(1300, 900 + n * 2)) * PACE;

// Когда стартует самая поздняя буква
export const matrixSpread = (len) => waveMs(Math.min(len, RAIN_MAX)) + WINDOW;

// Сколько всего длится анимация блока
export const matrixDuration = (len) => matrixSpread(len) + FALL_MAX + 150;

const rnd = (a, b) => a + Math.random() * (b - a);

// Режем падающую часть на слова (чтобы перенос строк работал как у обычного
// текста), а слова — на отдельные буквы
function build(text) {
  const wave = waveMs(text.length);
  let index = 0;
  return text.split(/(\s+)/).map((token) => {
    if (!token.trim()) return { space: token };
    const units = [];
    for (let i = 0; i < token.length; i += 1) {
      const progress = index / text.length;
      index += 1;
      units.push({
        s: token[i],
        // Позиция в тексте задаёт «волну» сверху вниз, случайность в окне
        // перемешивает соседей: буквы падают в случайном порядке, но дождь
        // идёт вниз по тексту
        d: Math.round(progress * wave + Math.random() * WINDOW),
        fy: -Math.round(rnd(60, 180)),
        dur: Math.round(rnd(FALL_MIN, FALL_MAX)),
      });
    }
    return { units };
  });
}

// Текст, буквы которого падают сверху на свои места в случайном порядке:
// пока падает, буква зелёная и чуть подсвечена, а как только встала на место,
// становится обычной, и это происходит, пока остальные ещё падают.
// После окончания анимации эти элементы заменяются обычным текстом.
export default function MatrixText({ text, instant }) {
  const [done, setDone] = useState(Boolean(instant));
  const cut = useMemo(() => headLength(text), [text]);
  const tokens = useMemo(() => (instant ? [] : build(text.slice(0, cut))), [text, cut, instant]);

  useEffect(() => {
    if (instant) return undefined;
    const id = setTimeout(() => setDone(true), matrixDuration(text.length) + 100);
    return () => clearTimeout(id);
  }, [text, instant]);

  if (done) return text;

  const tail = text.slice(cut);
  return (
    <span className="mx">
      {/* Диктору отдаём цельный текст, а не сотни отдельных букв */}
      <span className="pcon__sr">{text}</span>
      <span aria-hidden="true">
        <span className="mx__head">
          {tokens.map((tok, k) =>
            tok.space !== undefined ? (
              tok.space
            ) : (
              <span key={k} className="mx__w">
                {tok.units.map((u, j) => (
                  <span
                    key={j}
                    className="mx__u"
                    style={{ '--d': `${u.d}ms`, '--fy': `${u.fy}px`, '--dur': `${u.dur}ms` }}
                    data-s={u.s}
                  >
                    <i>{u.s}</i>
                  </span>
                ))}
              </span>
            ),
          )}
        </span>
        {/* Остаток длинного описания: без дождя, просто мягко проявляется,
            когда дождь над ним уже на середине */}
        {tail && (
          <span className="mx__tail" style={{ '--d': `${Math.round(matrixSpread(cut) * 0.45)}ms` }}>
            {tail}
          </span>
        )}
      </span>
    </span>
  );
}
