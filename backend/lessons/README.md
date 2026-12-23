# Уроки языков

Страница /lessons загружает собственный API. Вход с первого этажа находится в разделе «Что можно сделать на сайте».

## Настройка в Django

Выполните `python manage.py migrate --noinput`. В разделе Lessons откройте Directions. Каждая строка задаёт язык объяснений и изучаемый язык. Обратная пара редактируется отдельно. Для пяти языков создаются двадцать возможных пар. Двенадцать направлений включены для русского, английского и немецкого языков объяснений. Для каждой пары редактируются описание и задания, варианты ответа, пояснение, аудитория и порядок.

В Calendar slots добавьте доступные интервалы. В стандартной Django-админке этого проекта время вводится в UTC. На сайте часы показаны для Europe/Madrid с учётом летнего времени. Укажите длительность и тип (урок, IT или занято). Интервалы начинаются с четверти часа и защищены от пересечения общим уникальным индексом занятых четвертей часа. Для отменённых занятий интервал снова доступен.

В Bookings доступна запись и поле материалов для кабинета ученика. В Reviews включайте публикацию отзыва после его проверки. Приватные вопросы поступают в Feedback. Письма рассылки создаются в Newsletter, для отправки отметьте соответствующую галочку.

## Почта на сервере

Настройте подтверждённый адрес отправителя у почтового провайдера. Для Resend задайте в окружении бэкенда `EMAIL_HOST=smtp.resend.com`, `EMAIL_PORT=587`, `EMAIL_HOST_USER=resend`, `EMAIL_HOST_PASSWORD` (секрет SMTP), `EMAIL_USE_TLS=True`, `DEFAULT_FROM_EMAIL` (адрес подтверждённого домена). Коды входа отправляются непосредственно при входе. Код действует десять минут. Для локальной проверки можно использовать Django console email backend.

Для подтверждений, напоминаний за сутки и писем подписчикам настройте периодический запуск команды `python manage.py send_lesson_mail` из backend, например каждые пять минут. Процессу нужны та же база и SMTP-переменные. Команда отправляет ожидающие письма, сохраняет результат после успешной передачи провайдеру. Если соединение оборвалось после приёма письма провайдером, при повторном запуске возможен дубль. Ссылки отписки используют `LESSON_API_ORIGIN`, по умолчанию https://api.deniscodes.com. Ключи и пароли в репозиторий не добавляются.

## Общий административный календарь

Django Admin → Calendar slots → «Календарь расписания». Только суперпользователь.
Часовой пояс Europe/Madrid; сетка 06:00–00:00 с шагом 30 минут. Выберите
категорию и протяните мышью по сетке (один день или прямоугольник из нескольких
дней), затем проверьте выделение и сохраните. Дни можно также выбирать
отдельными переключателями в форме. По умолчанию работа добавляет 30 мин дороги в каждую
сторону, колледж — 60 мин; личное время, ручные IT-встречи и уроки — без
дороги, пока администратор не выберет иначе. Все ручные события поддерживают
0, 30, 60, 90 и 120 минут. Общая кнопка задаёт время в одну сторону и
сбрасывает оба переопределения; поля «Туда» и «Обратно» независимо позволяют
заменить общий выбор, в том числе явно выбрать 0. Старые события наследуют
прежнее симметричное время. Между двумя событиями резервируется максимум
из времени обратной дороги первого и дороги туда второго, а не их сумма.
Полоски дороги в календаре и серверные проверки используют фактическое
время каждой стороны. У автоматически подтверждённых IT-встреч сохраняется
прежняя политика (60 минут для выезда, 0 для онлайн); ручные блокировки
редактируются независимо, клиентские записи по-прежнему защищены. Повторение создаёт до 12 недель за одну транзакцию,
считая выбранную неделю. Если один интервал конфликтует, не сохраняется ни один.
Можно редактировать одну ручную блокировку, удалить её или удалить будущие
события её серии. Прошедшие события сохраняются. Интервалы, связанные с
заявками или историей уроков, открываются в стандартной админке, не удаляются
и не изменяются напрямую через сетку. Ручные IT/учебные события не являются
новыми доступными клиентам слотами. Публичный календарь по-прежнему возвращает
только анонимные занятые интервалы.

### Следующие этапы

- Единый календарь для страницы языковых уроков; собственное оформление.
- Клиентская регистрация/верификация через Resend, история заявок, управление
  и отмена не позднее 24 часов до встречи. Для повторного обращения —
  автоподстановка редактируемых контактных данных и адреса; дату, время и
  описание задачи никогда не переносить из прежней заявки автоматически.
- Международное автодополнение местоположений (предварительно Geoapify):
  поиск по стране/городу/улице с задержкой, выбранным языком, защитой квоты
  и возможностью ввода вручную. Полный адрес — только для личных встреч
  и выездов. Интеграция запланирована отдельно, внешние API пока не подключены.
- Реальная маршрутизация после адресов: закрытая настройка домашнего адреса
  администратора, адреса работы/колледжа и мест встреч. Google Maps Routes API
  сможет рассчитывать длительность и дорожную дистанцию для фактических пар
  адресов (дом → клиент, клиент → клиент, клиент → дом) с учётом выбранного
  транспорта и времени выезда. Предлагаемый резерв — +15 минут и округление
  вверх до ближайших 15 минут; точный маршрут между двумя соседними событиями
  заменит оценочный максимум двух буферов. Ручные переопределения сохранять.
  При отсутствии маршрута: менее 10 км — 30–45 мин (предлагаемый безопасный
  дефолт 45), 10–<20 км — 60, 20–<30 км — 90, 30 км и более — 120 как
  ориентир, не как верхний предел фактической дороги. Адреса и координаты
  не публикуются, запросы только с сервера и ограничены квотой; уточнить
  транспорт, стоимость/лимиты, условия провайдера и хранение данных.
  Этот этап пока не вызывает внешние API и не требует ключа/оплаты.
- После основного функционала: комплексная проверка браузеров и устройств,
  оптимизация и дополнительный аудит безопасности.

## Обновление — независимые кабинеты IT и уроков

- Новые канонические URL: `/it/account`, `/lessons/account`.
  Старые ссылки `/account?from=it` / `from=lessons` остаются рабочими.
- Все клиентские API авторизации, кабинета и профиля имеют префикс своего
  раздела: `/api/it/` или `/api/lessons/`. Кабинет возвращает только свои записи.
  Сервер выбирает область сессии по пути, не по присланным email/параметрам.
- Два независимых cookie-набора сессии и CSRF. Django admin сохраняет
  прежние cookie и никогда не использует клиентскую сессию. Старые общие
  клиентские сессии не принимаются; клиенты один раз входят заново.
- Верифицированный точный email по-прежнему соответствует прежнему
  идентификатору пользователя. При одинаковой почте владелец один,
  но сессии и контактные профили раздельные. Алиасы не сливаются.
- Миграция 0012: новый профиль уроков, существующие контакты клиентов с
  историей уроков копируются без адреса, IT-профиль не изменяется.
- Общие лимиты заявок, защита от мультиаккаунтов, лимиты OTP и календарь
  остаются общими. Добавлен общий лимит отправок по подписанному cookie
  браузера (10/час), чтобы разделение сессий его не удвоило.
- Выход из одного кабинета очищает только соответствующую сессию и вкладки.
  Кнопка записи сразу открывает форму текущего раздела.
- Для IT скрыта вкладка подписки на новости уроков; подписка не удаляется.
  Отдельную систему уведомлений добавим на следующем этапе.
- Развернуть backend с миграцией и frontend одной версии; перезагрузить
  открытые вкладки. Новых секретов и конфигурации не требуется.

Ниже — исторические описания предыдущих этапов; общая сессия/кабинет
в них заменены этим обновлением.

## Этап 1 — единый вход клиентов (IT + уроки)

Существующие адреса API `/api/lessons/login/`, `verify/`, `logout/` и
идентификаторы пользователей сохраняются. Оба раздела используют одну
Django-сессию и общий React-компонент входа. Прежние бронирования и подписки
остаются привязанными к своим владельцам. Незавершённые старые коды после
миграции больше не действуют: посетитель запрашивает новый.

Код состоит из 6 цифр, действует 10 минут, одноразовый, хранится в виде HMAC с
серверным секретом и привязан к сессии, запросившей письмо. После пяти неверных
попыток код больше не принимается. CSRF-проверка и обновление сессии при входе
сохраняются. Роль администратора не выдаётся через OTP.

Защита отправки писем: 60 секунд между отправками, не более 5 попыток
отправки на нормализованный email за 24 часа, 10 на сессию за час, общий
настраиваемый бюджет 60 попыток за 24 часа. Лимиты хранятся в БД, включая
неудачные обращения к почтовому сервису. Gmail/Googlemail с точками и
plus-алиасами делят один лимит, но существующие учётные записи не объединяются.
Глобальный бюджет защищает почтовую квоту, но не исключает намеренное
исчерпание бюджета; CAPTCHA и защита создания бронирований — следующий этап.

### Resend HTTPS на Render

На бесплатном Render SMTP 465/587 недоступен. Используем HTTPS API
`https://api.resend.com/emails` через встроенный Django email backend:

- Resend: добавьте и подтвердите отправляющий домен deniscodes.com
  (или выберите уже подтверждённый домен; не меняйте старые DNS-записи вслепую).
- Создайте ключ с правами Sending access, ограниченный этим доменом.
- В Render → personal-website → Environment установите:
  `EMAIL_BACKEND=core.resend_email.EmailBackend`,
  `RESEND_API_KEY=<секрет из Resend>`,
  `DEFAULT_FROM_EMAIL=DenisCodes <lessons@deniscodes.com>`
  (используйте адрес с действительно подтверждённого домена),
  `CLIENT_AUTH_DAILY_LIMIT=60` (необязательно).
- Не копируйте ключ в Git, frontend, ZIP, консоль или чат.
- Не требуется менять Build Command или Start Command.

Новый транспорт обрабатывает обычные текстовые письма и HTML-версию OTP.
Он применяется также к существующим Django-командам отправки уведомлений,
когда они запущены. Автоматический запуск команд для напоминаний и новые
шаблоны писем о заявках будут настроены в другом этапе. Вложений этот
транспорт пока не поддерживает. CI всегда использует локальную имитацию
почты, без действительного API-ключа.

Документация:
- https://resend.com/docs/dashboard/api-keys/permissions
- https://render.com/docs/outbound-connections

### Что остаётся после этого этапа

Верификация **перед** созданием IT-заявки и запрет обхода через старые API,
ограничение активных заявок по клиенту, адаптивная защита от мультиаккаунтов
и управление подозрительными заявками, единый личный кабинет, правило
отмены за 24 часа и сохранённые адреса, затем отзывы с рейтингом и
модерацией. В этом этапе поведение прежних форм бронирования не меняется.
Не считайте сайт полностью защищённым от заполнения расписания до этапа 2.

### Shared client cabinet

The passwordless account used by both pages now has a standalone frontend route
`/account?from=it` (or `from=lessons` for the light theme). GET
`/api/lessons/cabinet/?lang=en` returns the authenticated client's IT inquiries
and lesson bookings, including historical records, CSRF token and currently
allowed actions. The response is private and never cached. The canonical
anti-abuse identity is **not** used to read another mailbox's records.

The existing cancellation endpoints and lesson rescheduling share a 24-hour
notice boundary. There is no new IT rescheduling endpoint in this release;
the existing calendar and quota rules remain in place. Migration
`itdesk.0012` preserves the scheduled start and duration on new IT cancellations.
Previously erased times cannot be recovered. Profile editing and the expanded
review and notification features are separate future releases.

### Cabinet follow-up audit

The additional isolated test exercises ten independently OTP-authenticated
accounts with the shared booking limits and rejects every attempt to mutate
another account's records. Cancelled lesson dates are now independent of
subsequent changes to the reusable calendar slot (migration 0009). Existing
cancelled lessons are initialized from their currently stored interval, not
from an unavailable historical version of that interval. Cross-tab login and
logout invalidate the rendered cabinet without storing private data in
browser storage. Returning to a tab revalidates the session, even if a dialog
was open. Visual/design polish is deferred until the remaining client
functionality is complete.

### Client profile and safe transfers

Migration 0010 adds a private profile associated with the exact authenticated
user, and a shared successful-transfer log. Verified email cannot be edited.
Saved addresses are opt-in, can be removed independently, and never update
historical inquiries. Future forms reuse only contact defaults (not previous
requests, dates, or formats). The stored contact-language preference is
available for future correspondence; existing request language remains the
page language.

Automatically reserved confirmed IT meetings can now be rescheduled from the
shared cabinet. The same schedule lock, actual duration, independent travel
buffers, existing appointments and lead times are checked before the original
interval is released. Manual legacy IT appointments remain admin-managed.
Cancellation and rescheduling of an existing meeting need at least 24 elapsed
hours; destination eligibility uses its service-format rules. New clients
have three successful transfers per Barcelona day by default, trusted clients
five. Admin can change both defaults or assign an individual override. These
are independent of new booking quotas, shared across lessons and IT, and
count successful changes rather than clicks or rejected attempts. Gmail
canonicalization is for quota enforcement only, not sharing private records.
The existing mail queue is used; new notification automation is deferred.
