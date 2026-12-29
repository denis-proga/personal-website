// Mirrors backend/itdesk/service_area.py; the server always has the last word.
const SERVED=['barcelona','girona','gerona','tarragona','lleida','lerida'];
const PROVINCES='Albacete|Alicante|Alacant|Almería|Álava|Araba|Asturias|Ávila|Badajoz|'+
  'Illes Balears|Islas Baleares|Balears, Illes|Barcelona|Bizkaia|Vizcaya|Burgos|Cáceres|Cádiz|Cantabria|'+
  'Castellón|Castelló|Ciudad Real|Córdoba|A Coruña|La Coruña|Coruña, A|Cuenca|Gipuzkoa|Guipúzcoa|Girona|Gerona|'+
  'Granada|Guadalajara|Huelva|Huesca|Jaén|León|Lleida|Lérida|Lugo|Madrid|Málaga|Murcia|Navarra|Nafarroa|'+
  'Ourense|Orense|Palencia|Las Palmas|Palmas, Las|Pontevedra|La Rioja|Rioja, La|Salamanca|Santa Cruz de Tenerife|'+
  'Segovia|Sevilla|Soria|Tarragona|Teruel|Toledo|Valencia|València|Valladolid|Zamora|Zaragoza|Ceuta|Melilla';
const normalized=value=>value.toLowerCase().normalize('NFKD').replace(/\p{M}/gu,'').trim();
export const KNOWN=new Set(PROVINCES.split('|').map(normalized));

// '' while the name is empty or served; unfinished text is only 'unknown'.
export function provinceProblem(value) {
  const name=normalized(value||'');
  if(!name||SERVED.includes(name))return '';
  return KNOWN.has(name)?'provinceNotServed':'provinceUnknown';
}
