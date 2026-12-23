export const MADRID = 'Europe/Madrid';

export function validateCabinet(data, scope) {
  if (typeof data?.csrf !== 'string' || typeof data?.email !== 'string' ||
      typeof data?.name !== 'string' || typeof data?.subscribed !== 'boolean' ||
      !Number.isFinite(Date.parse(data?.now)) || !Array.isArray(data?.items) ||
      !data.items.every(item => typeof item.id === 'string' &&
        ['it', 'lesson'].includes(item.kind) && ['upcoming', 'history'].includes(item.group) &&
        ['new', 'contacted', 'confirmed', 'done', 'cancelled', 'past'].includes(item.status) &&
        (item.start == null || Number.isFinite(Date.parse(item.start))) &&
        ['canCancel', 'canMove', 'canReview'].every(key => typeof item[key] === 'boolean')) ||
      (!data.email && (data.items.length || data.notifications)) ||
      (data.notificationVersion===1 && data.email && (!data.notifications ||
        !['reminder','review','remindersEnabled','enabled'].every(k=>typeof data.notifications[k]==='boolean') ||
        ![6,12,24].includes(data.notifications.reminderHours))) ||
      (scope && (data.scope!==scope || data.items.some(item=>item.kind!==(scope==='it'?'it':'lesson')) ||
        (scope==='lessons' && (data.profile?.saveAddress || Object.keys(data.profile?.address||{}).length))))) throw new Error('Invalid cabinet response');
  return data;
}

export function visibleItems(items, group, filter) {
  return items.filter(item => item.group === group && (filter === 'all' || filter === item.kind))
    .sort((a, b) => {
      if (group === 'upcoming' && Boolean(a.start) !== Boolean(b.start)) return a.start ? -1 : 1;
      const date = item => Date.parse(item.start || item.created) || 0;
      return group === 'upcoming' && a.start ? date(a) - date(b) : date(b) - date(a);
    });
}

const dateKey = new Intl.DateTimeFormat('sv-SE', { timeZone: MADRID, dateStyle: 'short' });
export function timeRange(item, locale) {
  if (!item.start || !item.end) return '';
  const time = new Intl.DateTimeFormat(locale, {timeZone: MADRID, hour: '2-digit', minute: '2-digit', hourCycle: 'h23'});
  const start = new Date(item.start), end = new Date(item.end);
  // 00:00 is the next day, never a negative/reversed interval.
  if (dateKey.format(start) !== dateKey.format(end)) {
    const next = new Intl.DateTimeFormat(locale, {timeZone: MADRID, day:'numeric', month:'short', hour:'2-digit', minute:'2-digit', hourCycle:'h23'});
    return time.format(start) + ' – ' + next.format(end);
  }
  return time.format(start) + '–' + time.format(end);
}

// Let the open page age gracefully without polling the free backend.
// This can only remove actions; the server always rechecks before writing.
export function currentItems(items, now) {
  return items.map(item => {
    if (item.group !== 'upcoming' || !item.start) return item;
    if (Date.parse(item.end) <= now) return {...item, group:'history', status:'past', canCancel:false, canMove:false};
    if (Date.parse(item.start) - now < 86400000) return {...item, canCancel:false, canMove:false};
    return item;
  });
}
