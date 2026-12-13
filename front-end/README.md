# Portfolio — Frontend

React + Vite. Одностраничный сайт с scroll-анимациями.
Бэкенд: Django 6 + MySQL, REST API на `http://127.0.0.1:8000/api/`.

## Установка

```bash
cd frontend
npm install
npm run dev
```

Дев-сервер: `http://localhost:5173`, запросы на `/api/*` проксируются на Django (см. `vite.config.js`).

## Структура

```
src/
  api/            axios-клиент + функции под /api/projects/, /stacks/, /comments/, /likes/
  components/
    IntroAnimation/   3D въезд в монитор при загрузке (Three.js) — ЗАГЛУШКА, детальный шаг далее
    Header/           инициалы, соцсети, ссылка на резюме, переключатель темы
    TypingText/       переиспользуемый "печатающийся" текст с моргающим курсором
    SkullAnimation/   3D череп с языками программирования (Three.js) — ЗАГЛУШКА
    StackSection/     иконки стека, кликабельные -> PDF-конспекты
    ProjectCard/       карточка одного проекта
    ProjectsGrid/      сетка карточек, тянет /api/projects/
  context/        ThemeContext (тёмная/светлая тема)
  hooks/          useScrollSpeed — скорость скролла для анимаций, завязанных на неё
  i18n/           i18next, 5 языков: ru, uk, en, es, de
  styles/         variables.css (палитра), global.css (сброс + reduced-motion)
```

## Что уже сделано

- Базовый скелет всех секций в правильном порядке скролла
- i18n на 5 языков с ключами-плейсхолдерами
- Тема (тёмная/светлая) через CSS-переменные и `data-theme`
- Хук скорости скролла (для GSAP ScrollTrigger scrub)
- Печатающийся текст как переиспользуемый компонент
- API-клиент под готовые Django-эндпоинты

## Дальше по плану (отдельные детальные шаги)

1. IntroAnimation — реальная Three.js сцена (стол, монитор, tunnel-zoom)
2. SkullAnimation — 3D-череп + ротация языков программирования
3. GSAP ScrollTrigger интеграция во все секции + привязка к useScrollSpeed
4. Клик по иконке стека -> просмотр PDF (300 стр.) — выбрать формат
5. Формат/дизайн карточки проекта — финальная вёрстка
6. Реальный контент Header (соцсети, инициалы, описание)
7. Django: подключить резюме как отдельную страницу/эндпоинт

## Public portfolio snapshot

The frontend can read a small JSON file from Cloudinary while Django wakes up.
Use the same Cloudinary credentials the backend uses for project media.

1. With the backend configured for the database you want to publish, run
   `python manage.py publish_portfolio_snapshot` from `backend`. This uploads
   the public stack and projects and prints the Cloudinary delivery URL.
2. On the backend set `PORTFOLIO_SNAPSHOT_ENABLED=True`. Saved changes and
   deletions in the Django admin republish the file after the transaction
   commits. If publication fails, the admin displays a warning. Rerun the
   management command to retry.
3. In the frontend build environment set `VITE_PORTFOLIO_SNAPSHOT_URL` to
   `https://res.cloudinary.com/<cloud-name>/raw/upload/portfolio-data-v1.json`
   for the standard Cloudinary delivery domain. Use the same host as the
   printed URL and omit its version segment (`v123…/`) so each update uses
   the same address. Deploy the frontend once to pick up the setting.

On entry, a live API response can open the site immediately. Otherwise the
frontend waits up to 1.2 seconds for the shared snapshot before falling back to
the browser cache or bundled snapshot. The page mounts once. Subsequent Django
admin edits update the CDN file without a frontend rebuild, subject to CDN
invalidation time. The snapshot contains only the existing public project
and stack API fields.
