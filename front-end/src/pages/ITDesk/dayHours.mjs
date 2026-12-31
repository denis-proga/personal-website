const minutesOf = time => Number(time.slice(0, 2)) * 60 + Number(time.slice(3));

// One button per half hour. The first start after a busy stretch and the time
// already chosen always stay, so a gap at a quarter hour is not lost.
export function dayHours(starts, chosen = '') {
  const known = new Set(starts.map(minutesOf));
  const shown = starts.filter(time => minutesOf(time) % 30 === 0 || !known.has(minutesOf(time) - 15) || time === chosen);
  return [['morning', 0, 720], ['afternoon', 720, 1080], ['evening', 1080, 1440]]
    .map(([part, from, to]) => ({ part, times: shown.filter(time => minutesOf(time) >= from && minutesOf(time) < to) }))
    .filter(group => group.times.length);
}
