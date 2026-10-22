// Возврат на главную со страницы проекта: помним, где пользователь был.
//
// sessionStorage живёт всю жизнь вкладки и переживает переходы react-router
// (страница не перезагружается), поэтому подходит для передачи позиции между
// главной и страницей проекта. Тот же приём уже работает у страницы резюме.
export const SKIP_INTRO_KEY = 'portfolio_skip_intro_once';
export const SCROLL_KEY = 'portfolio_return_scroll';

// Вызывается в момент перехода с карточки: запоминаем текущую прокрутку и
// просим главную не проигрывать интро при возврате.
export function rememberHomePosition() {
  try {
    sessionStorage.setItem(SCROLL_KEY, String(Math.round(window.scrollY)));
    sessionStorage.setItem(SKIP_INTRO_KEY, 'true');
  } catch {
    /* приватный режим — вернёмся в начало, это не критично */
  }
}

// Только флаг пропуска интро (кнопка «Назад» на странице проекта).
export function markSkipIntro() {
  try {
    sessionStorage.setItem(SKIP_INTRO_KEY, 'true');
  } catch {
    /* см. выше */
  }
}

// Чистое чтение, без стирания: React.StrictMode в деве вызывает
// инициализатор useState дважды, и стирание здесь съело бы значение раньше,
// чем его реально использует второй вызов.
export function readSavedScroll() {
  try {
    const raw = sessionStorage.getItem(SCROLL_KEY);
    if (raw === null) return null;
    const value = Number(raw);
    return Number.isFinite(value) && value > 0 ? value : null;
  } catch {
    return null;
  }
}

export function clearSavedScroll() {
  try {
    sessionStorage.removeItem(SCROLL_KEY);
  } catch {
    /* см. выше */
  }
}
