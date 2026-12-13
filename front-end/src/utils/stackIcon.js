export function stackIconKey(name) {
  const key = String(name ?? '').toLowerCase().replace(/[^a-z0-9]/g, '');
  return key === 'gitgithub' || key === 'github' ? 'github' : key;
}
