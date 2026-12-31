"""Small, self-contained, localized multipart transactional messages.

HTML is built from escaped text and fixed HTTPS destinations. Never include a
client's task, full address, phone, notes, review text, child name or OTP in a message.
Initial bookings include the requested contact name and city only.
"""
from datetime import timedelta
from html import escape
from zoneinfo import ZoneInfo
from django.conf import settings
from django.utils import timezone
from django.utils.translation import override

# Each event has a heading, body and action. Wording intentionally describes
# the saved event and asks the recipient to check the current cabinet.
COPY = {
'ru': {
 'service': ('IT-услуги','Языковые уроки'), 'ref':'Номер записи', 'when':'Дата и время','old':'Было','new':'Стало','zone':'Время Барселоны',
 'account':'Открыть личный кабинет','history':'Открыть историю','admin':'Открыть в админке','preferences':'Настройки уведомлений','review_action':'Оставить отзыв',
 'review_hint':'Буду рад честному отзыву о нашей работе. Оценка может быть любой.',
 'reply_hint':'В личном кабинете доступен новый ответ.', 'current':'Актуальная информация и управление записью — в личном кабинете.',
 'optional':'Дополнительные письма можно отключить в настройках уведомлений.',
 'staff_body':'Событие зарегистрировано. Личные данные доступны только в защищённой админке.',
 'unsubscribe':'Отписаться от новостей', 'unscheduled':'Время будет согласовано',
 'events': {
  'received':('Заявка получена','Я получил вашу заявку. Время встречи пока не подтверждено.'),
  'contacted':('Заявка на обсуждении','Мы перешли к согласованию деталей заявки.'),
  'confirmed':('Запись подтверждена','Время для вашей встречи зарезервировано.'),
  'rescheduled':('Время встречи изменено','Запись успешно изменена. Проверьте новое время.'),
  'cancelled':('Запись отменена','Забронированное время освобождено.'),
  'reply':('Новый ответ на заявку','Откройте личный кабинет, чтобы прочитать ответ.'),
  'reminder':('Напоминание о встрече','Напоминаю о нашей запланированной встрече.'),
  'done':('Услуга выполнена','Спасибо за встречу! Запись отмечена как выполненная.'),
  'review':('Новый отзыв на модерацию','Клиент оставил отзыв о выполненной услуге.'),
  'route':('Проверь дорогу','Проверь дорогу до клиента.'),
  'weekly':('Повтор каждую неделю','Клиент включил повтор урока. Время ниже бронируется каждую неделю.'),
  'weeklyEnd':('Повтор остановлен','Клиент выключил повтор. Уже забронированные уроки остаются.'),
 }},
'uk': {
 'service': ('IT-послуги','Мовні уроки'), 'ref':'Номер запису','when':'Дата й час','old':'Було','new':'Стало','zone':'Час Барселони',
 'account':'Відкрити особистий кабінет','history':'Відкрити історію','admin':'Відкрити в адмінці','preferences':'Налаштування сповіщень','review_action':'Залишити відгук',
 'review_hint':'Буду радий чесному відгуку про нашу роботу. Оцінка може бути будь-якою.',
 'reply_hint':'В особистому кабінеті є нова відповідь.', 'current':'Актуальна інформація та керування записом — в особистому кабінеті.',
 'optional':'Додаткові листи можна вимкнути в налаштуваннях сповіщень.',
 'staff_body':'Подію зареєстровано. Особисті дані доступні лише в захищеній адмінці.',
 'unsubscribe':'Відписатися від новин','unscheduled':'Час буде узгоджено',
 'events': {
  'received':('Заявку отримано','Я отримав вашу заявку. Час зустрічі ще не підтверджено.'),
  'contacted':('Заявка на обговоренні','Ми перейшли до узгодження деталей заявки.'),
  'confirmed':('Запис підтверджено','Час для вашої зустрічі зарезервовано.'),
  'rescheduled':('Час зустрічі змінено','Запис успішно змінено. Перевірте новий час.'),
  'cancelled':('Запис скасовано','Заброньований час звільнено.'),
  'reply':('Нова відповідь на заявку','Відкрийте особистий кабінет, щоб прочитати відповідь.'),
  'reminder':('Нагадування про зустріч','Нагадую про нашу заплановану зустріч.'),
  'done':('Послугу виконано','Дякую за зустріч! Запис позначено як виконаний.'),
  'review':('Новий відгук на модерацію','Клієнт залишив відгук про виконану послугу.'),
  'route':('Перевір дорогу','Перевір дорогу до клієнта.'),
  'weekly':('Повтор щотижня','Клієнт увімкнув повтор уроку. Час нижче бронюється щотижня.'),
  'weeklyEnd':('Повтор зупинено','Клієнт вимкнув повтор. Уже заброньовані уроки залишаються.'),
 }},
'en': {
 'service': ('IT services','Language lessons'),'ref':'Reference','when':'Date and time','old':'Previous','new':'New time','zone':'Barcelona local time',
 'account':'Open my account','history':'Open history','admin':'Open admin','preferences':'Notification settings','review_action':'Leave a review',
 'review_hint':'I would appreciate your honest feedback. Any rating is welcome.',
 'reply_hint':'A new reply is available in your account.', 'current':'Check your account for the current details and to manage your appointment.',
 'optional':'You can turn off optional emails in your notification settings.',
 'staff_body':'The event was recorded. Personal details are available only in the protected admin area.',
 'unsubscribe':'Unsubscribe from news','unscheduled':'Time to be agreed',
 'events': {
  'received':('Request received','I received your request. The appointment time is not confirmed yet.'),
  'contacted':('Request under discussion','We are arranging the details of your request.'),
  'confirmed':('Appointment confirmed','Your appointment time is reserved.'),
  'rescheduled':('Appointment time changed','Your booking was updated. Please check the new time.'),
  'cancelled':('Appointment cancelled','The reserved time has been released.'),
  'reply':('New reply to your request','Open your account to read the reply.'),
  'reminder':('Appointment reminder','This is a reminder of our upcoming appointment.'),
  'done':('Service completed','Thank you for meeting with me! Your appointment has been marked complete.'),
  'review':('New review awaiting moderation','A client submitted a review for a completed service.'),
  'route':('Check the trip','Check the trip to the client.'),
  'weekly':('Weekly lesson','The client switched on the weekly lesson. The time below is booked every week.'),
  'weeklyEnd':('Weekly lesson stopped','The client switched off the repeat. Lessons already booked remain.'),
 }},
'es': {
 'service': ('Servicios informáticos','Clases de idiomas'),'ref':'Referencia','when':'Fecha y hora','old':'Antes','new':'Nueva hora','zone':'Hora de Barcelona',
 'account':'Abrir mi cuenta','history':'Abrir historial','admin':'Abrir administración','preferences':'Ajustes de notificaciones','review_action':'Dejar una reseña',
 'review_hint':'Agradeceré tu opinión sincera. Cualquier valoración es bienvenida.',
 'reply_hint':'Hay una nueva respuesta en tu cuenta.', 'current':'Consulta tu cuenta para ver los datos actualizados y gestionar tu cita.',
 'optional':'Puedes desactivar los correos opcionales en los ajustes de notificaciones.',
 'staff_body':'Se ha registrado el evento. Los datos personales solo están disponibles en la administración protegida.',
 'unsubscribe':'Cancelar suscripción a novedades','unscheduled':'Horario por acordar',
 'events': {
  'received':('Solicitud recibida','He recibido tu solicitud. La hora de la cita aún no está confirmada.'),
  'contacted':('Solicitud en curso','Estamos concretando los detalles de tu solicitud.'),
  'confirmed':('Cita confirmada','El horario de tu cita está reservado.'),
  'rescheduled':('Horario de la cita cambiado','Tu reserva se ha actualizado. Comprueba el nuevo horario.'),
  'cancelled':('Cita cancelada','Se ha liberado el horario reservado.'),
  'reply':('Nueva respuesta a tu solicitud','Abre tu cuenta para leer la respuesta.'),
  'reminder':('Recordatorio de cita','Te recuerdo nuestra próxima cita.'),
  'done':('Servicio completado','¡Gracias por la cita! Tu reserva se ha marcado como completada.'),
  'review':('Nueva reseña pendiente de moderación','Un cliente ha escrito una reseña de un servicio completado.'),
  'route':('Revisa el trayecto','Revisa el trayecto hasta el cliente.'),
  'weekly':('Clase semanal','El cliente ha activado la clase semanal. La hora indicada se reserva cada semana.'),
  'weeklyEnd':('Clase semanal detenida','El cliente ha desactivado la repetición. Las clases ya reservadas se mantienen.'),
 }},
'de': {
 'service': ('IT-Dienstleistungen','Sprachunterricht'),'ref':'Referenz','when':'Datum und Uhrzeit','old':'Bisher','new':'Neue Zeit','zone':'Ortszeit Barcelona',
 'account':'Mein Konto öffnen','history':'Verlauf öffnen','admin':'Verwaltung öffnen','preferences':'Benachrichtigungseinstellungen','review_action':'Bewertung abgeben',
 'review_hint':'Ich freue mich über ehrliches Feedback. Jede Bewertung ist willkommen.',
 'reply_hint':'In Ihrem Konto gibt es eine neue Antwort.', 'current':'Aktuelle Angaben und die Terminverwaltung finden Sie in Ihrem Konto.',
 'optional':'Optionale E-Mails können Sie in den Benachrichtigungseinstellungen deaktivieren.',
 'staff_body':'Das Ereignis wurde erfasst. Persönliche Daten sind nur in der geschützten Verwaltung verfügbar.',
 'unsubscribe':'Neuigkeiten abbestellen','unscheduled':'Termin wird vereinbart',
 'events': {
  'received':('Anfrage erhalten','Ich habe Ihre Anfrage erhalten. Der Termin ist noch nicht bestätigt.'),
  'contacted':('Anfrage in Abstimmung','Wir stimmen die Einzelheiten Ihrer Anfrage ab.'),
  'confirmed':('Termin bestätigt','Ihre Terminzeit ist reserviert.'),
  'rescheduled':('Terminzeit geändert','Ihre Buchung wurde geändert. Prüfen Sie die neue Zeit.'),
  'cancelled':('Termin abgesagt','Die reservierte Zeit wurde freigegeben.'),
  'reply':('Neue Antwort auf Ihre Anfrage','Öffnen Sie Ihr Konto, um die Antwort zu lesen.'),
  'reminder':('Terminerinnerung','Dies ist eine Erinnerung an unseren bevorstehenden Termin.'),
  'done':('Dienstleistung abgeschlossen','Vielen Dank für den Termin! Ihre Buchung wurde als abgeschlossen markiert.'),
  'review':('Neue Bewertung zur Moderation','Ein Kunde hat eine abgeschlossene Dienstleistung bewertet.'),
  'route':('Fahrt prüfen','Bitte prüfe die Fahrt zum Kunden.'),
  'weekly':('Wöchentlicher Unterricht','Der Kunde hat die Wiederholung eingeschaltet. Die Zeit unten wird jede Woche gebucht.'),
  'weeklyEnd':('Wiederholung beendet','Der Kunde hat die Wiederholung ausgeschaltet. Bereits gebuchte Stunden bleiben bestehen.'),
 }},
}


# Minimal appointment information, separate from free-text task and exact
# address. Names in owner mail require an explicitly configured work mailbox.
BOOKING_FIELDS = {
 'ru': ('Как обращаться', 'Город выезда', 'Формат', 'Консультация', 'Обсуждение проекта','Для ребёнка','Для себя','Языки','Новая запись клиента','Новая заявка клиента','Клиент зарегистрировал встречу. Проверьте детали в админке.','Получена новая заявка. Детали доступны в админке.'),
 'uk': ('Як звертатися', 'Місто виїзду', 'Формат', 'Консультація', 'Обговорення проєкту','Для дитини','Для себе','Мови','Новий запис клієнта','Нова заявка клієнта','Клієнт зареєстрував зустріч.','Отримано нову заявку.'),
 'en': ('Contact name', 'Visit city', 'Format', 'Consultation', 'Project discussion','For a child','For myself','Languages','New client booking','New client request','A client booked an appointment.','A new request was received.'),
 'es': ('Nombre de contacto', 'Ciudad de la visita', 'Formato', 'Consulta', 'Consulta de proyecto','Para un niño','Para mí','Idiomas','Nueva cita','Nueva solicitud','Un cliente ha reservado una cita.','Se ha recibido una solicitud.'),
 'de': ('Ansprechname', 'Ort des Besuchs', 'Format', 'Beratung', 'Projektbesprechung','Für ein Kind','Für mich','Sprachen','Neue Buchung','Neue Anfrage','Ein Kunde hat einen Termin gebucht.','Eine neue Anfrage wurde erhalten.'),
}

FAMILY = {'ru':'Для группы','uk':'Для групи','en':'For a group','es':'Para un grupo','de':'Für eine Gruppe'}


def booking_rows(notice, item, language):
    if notice.event not in ('received','confirmed'):
        return []
    name_label, city_label, format_label, advice, project, child, adult, langs, *_ = BOOKING_FIELDS[language]
    # The client already owns the data. For staff, only a deliberate work
    # mailbox setting authorizes the extra name/city information.
    named = not notice.staff or bool(settings.MAIL_ADMIN_EMAIL)
    rows=[]
    if notice.scope == 'it':
        if named and item.name.strip():
            rows.append((name_label,item.name.strip()))
        formats=dict(zip(FORMAT_KEYS,FORMATS[language]))
        label={'advice':advice,'project':project}.get(item.mode,formats.get(item.mode,''))
        if item.mode in ('advice','project') and item.consultation_mode:
            label += ' · ' + formats.get(item.consultation_mode,'')
        if label:
            rows.append((format_label,label))
        home=item.mode=='visit' or (item.mode in ('advice','project') and item.consultation_mode=='home')
        if named and home and item.city:
            rows.append((city_label,item.city))
    else:
        from django.conf.locale import LANG_INFO
        def lang_name(code):
            return LANG_INFO.get(code,{}).get('name_local',code)
        rows.append((langs,lang_name(item.direction.source)+' → '+lang_name(item.direction.target)))
        learners=FAMILY[language] if item.who == 'family' else child if item.child else adult
        formats=dict(zip(FORMAT_KEYS,FORMATS[language]))
        rows.append((format_label,' · '.join(filter(None,(formats.get(item.consultation_mode,''),learners)))))
        # Only the adult who booked is named, never the learners of a family.
        contact=item.contact_name if item.who else '' if item.child else item.learner
        if named and contact.strip():
            rows.append((name_label,contact.strip()))
        if named and item.consultation_mode == 'home' and item.city:
            rows.append((city_label,item.city))
    return rows


# Short status badges and appointment formats, distinct from full headings.
BADGES = {
 'ru':('На рассмотрении','Подтверждено','Новое время','Отменено','Новый ответ','Напоминание','Выполнено','На модерации','На обсуждении','Проверить дорогу','Каждую неделю','Остановлено'),
 'uk':('На розгляді','Підтверджено','Новий час','Скасовано','Нова відповідь','Нагадування','Виконано','На модерації','На обговоренні','Перевірити дорогу','Щотижня','Зупинено'),
 'en':('Pending','Confirmed','New time','Cancelled','New reply','Reminder','Completed','Awaiting moderation','In discussion','Check trip','Weekly','Stopped'),
 'es':('Pendiente','Confirmada','Nueva hora','Cancelada','Nueva respuesta','Recordatorio','Completada','Pendiente de moderación','En curso','Revisar trayecto','Semanal','Detenida'),
 'de':('In Prüfung','Bestätigt','Neue Zeit','Abgesagt','Neue Antwort','Erinnerung','Abgeschlossen','In Moderation','In Abstimmung','Fahrt prüfen','Wöchentlich','Beendet'),
}
FORMAT_KEYS=('visit','remote','online','home','project','callback')
FORMATS = {
 'ru':('Выезд','Удалённо','Онлайн','На дому','Проект','Помощь с заявкой'),
 'uk':('Виїзд','Віддалено','Онлайн','Вдома','Проєкт','Допомога із заявкою'),
 'en':('On-site visit','Remote assistance','Online','At your location','Project','Request assistance'),
 'es':('Visita a domicilio','Asistencia remota','En línea','A domicilio','Proyecto','Ayuda con la solicitud'),
 'de':('Vor-Ort-Besuch','Fernhilfe','Online','Bei Ihnen vor Ort','Projekt','Hilfe mit der Anfrage'),
}
BADGE_KEYS=('received','confirmed','rescheduled','cancelled','reply','reminder','done','review','contacted','route','weekly','weeklyEnd')


def time_label(start, duration):
    zone = ZoneInfo('Europe/Madrid')
    local = timezone.localtime(start, zone)
    end = timezone.localtime(start + timedelta(minutes=duration), zone)
    ending = end.strftime('%H:%M' if end.date() == local.date() else '%d.%m.%Y %H:%M')
    return f'{local:%d.%m.%Y %H:%M}–{ending}'


def appointment_payload(notice, item, recipient, language, review=False, admin_link='', body_text=''):
    language = language if language in COPY else 'en'
    c = COPY[language]
    heading, body = c['events'][notice.event]
    service = c['service'][notice.scope == 'lessons']
    if notice.scope == 'it':
        with override(language if language in COPY else 'en'):
            title = item.service.title if item.service_id else service
        kind = item.consultation_mode if item.mode in ('advice','project') and item.consultation_mode else item.mode
        label = dict(zip(FORMAT_KEYS,FORMATS[language])).get(kind,'')
        if label and notice.event not in ('received','confirmed'):
            title += ' · ' + label
        ref = str(item.ref)[:8]
    else:
        # Never include the learner's name, including children's names.
        ref = str(item.pk)
        from django.conf.locale import LANG_INFO
        target = item.direction.target
        title = f"{service} · {LANG_INFO.get(target, {}).get('name_local', target)}"
    url = f'https://deniscodes.com/{notice.scope}/account'
    action = c['account']
    if notice.staff:
        if notice.event in ('received','confirmed'):
            words = BOOKING_FIELDS[language]
            heading = words[8] if notice.event=='confirmed' else words[9]
            body = words[10] if notice.event=='confirmed' else words[11]
        else:
            body = body_text or c['staff_body']
        url = admin_link
        action = c['admin']
    elif notice.event in ('cancelled', 'done'):
        url += '?tab=history'
        action = c['history']
        if review:
            body += ' ' + c['review_hint']
            action = c['review_action']
    if notice.reply_changed and notice.event != 'reply' and not notice.staff:
        body += ' ' + c['reply_hint']
    rows = [(c['ref'], '#' + ref)]
    if notice.event == 'rescheduled' and notice.previous_start and notice.previous_duration:
        rows.append((c['old'], time_label(notice.previous_start, notice.previous_duration)))
    if notice.start and notice.duration:
        rows.append((c['new'] if notice.event == 'rescheduled' else c['when'], time_label(notice.start, notice.duration)))
        rows.append((c['zone'], 'Europe/Madrid'))
    elif notice.event in ('received','contacted'):
        rows.append((c['when'], c['unscheduled']))
    rows.extend(booking_rows(notice,item,language))
    fine = c['staff_body'] if notice.staff else c['current']
    if notice.staff and notice.event in ('received','confirmed'):
        fine = 'Полное описание задачи и контактные данные доступны в защищённой админке.' if language=='ru' else c['staff_body']
    if notice.event == 'reminder' or review:
        fine += ' ' + c['optional']
    badge = dict(zip(BADGE_KEYS,BADGES[language]))[notice.event]
    tone = 'danger' if notice.event=='cancelled' else 'warning' if notice.event in ('received','contacted','review','route') else 'success'
    return render(notice.scope, recipient, f'DenisCodes · {service} · {heading}', service, heading,
                  body, title, rows, url, action, fine, badge=badge,tone=tone,changed=notice.event=='rescheduled')


def render(scope, recipient, subject, service, heading, body, title, rows, url, action, fine, badge='',tone='success',changed=False):
    palette = ('#faf8f3','#fffefa','#c9ccc4','#172e24','#567064','#315c49','#fff') if scope == 'lessons' else (
        '#151917','#202623','#48504a','#f4f3ed','#b9bcb7','#ffaf69','#27190b')
    base,panel,line,ink,muted,primary,on_primary=palette
    # All dynamic content and links must be escaped (including administrator content).
    e = lambda value: escape(str(value), quote=True)
    tones = {'success':('#20392e','#a5d9b8'),'warning':('#392f23','#ffd3a0'),'danger':('#382825','#f2a49d')} if scope=='it' else {
        'success':('#e5efe3','#2b6548'),'warning':('#fbefd8','#885b21'),'danger':('#f9eae5','#9d453b')}
    badge_bg,badge_ink=tones[tone]
    status = (f'<p style="margin:0 0 12px"><span style="display:inline-block;background:{badge_bg};color:{badge_ink};border-radius:6px;padding:5px 9px;font-size:12px;font-weight:bold">{e(badge)}</span></p>' if badge else '')
    details = ''
    for i,(k,v) in enumerate(rows):
        value_style = (f'color:{muted};text-decoration:line-through' if changed and len(rows)==4 and i==1
                       else f'color:{primary}' if changed and i==len(rows)-2 else f'color:{ink}')
        details += f'<tr><td style="padding:8px 0;color:{muted};font-size:13px;border-top:1px solid {line};vertical-align:top">{e(k)}</td><td style="padding:8px 0 8px 12px;{value_style};font-size:13px;font-weight:bold;border-top:1px solid {line}">{e(v)}</td></tr>'
    html = f'''<div style="background:{base};color:{ink};padding:28px 14px;font-family:Arial,sans-serif;line-height:1.55">
<div style="max-width:500px;margin:auto;background:{panel};color:{ink};border:1px solid {line};border-radius:14px;padding:24px">
<p style="color:{primary};font-weight:bold;margin:0">DenisCodes</p><p style="font-size:13px;color:{muted};margin:4px 0 24px">{e(service)}</p>
{status}<h1 style="font-size:24px;line-height:1.25;color:{ink};margin:0 0 14px">{e(heading)}</h1>
<p style="font-size:15px;margin:0 0 18px">{e(body).replace(chr(10),'<br>')}</p>
{f'<div style="background:{base};border:1px solid {line};border-radius:9px;padding:14px;margin:0 0 20px"><p style="font-weight:bold;margin:0 0 10px">{e(title)}</p><table role="presentation" cellspacing="0" style="width:100%;border-collapse:collapse">{details}</table></div>' if title or rows else ''}
<p style="margin:0 0 18px"><a href="{e(url)}" style="display:block;text-align:center;padding:12px 10px;font-weight:bold;font-size:15px;text-decoration:none;background:{primary};color:{on_primary};border-radius:8px">{e(action)} →</a></p>
<p style="font-size:13px;line-height:1.6;color:{muted}">{e(fine)}</p>
<p style="border-top:1px solid {line};padding-top:16px;margin:18px 0 0;font-size:12px;color:{muted}">DenisCodes · deniscodes.com</p>
</div></div>'''
    plain = '\n\n'.join(filter(None,[f'DenisCodes · {service}',heading,body,title,
        '\n'.join(f'{k}: {v}' for k,v in rows),f'{action}: {url}',fine,'DenisCodes · deniscodes.com']))
    return {'from': settings.DEFAULT_FROM_EMAIL, 'to': [recipient], 'subject': subject, 'html': html, 'text': plain}
