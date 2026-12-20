// International dialling prefixes (shared with the server validation). Shared
// prefixes such as +1 are a single choice. No assertion that a number exists.
export const callingCodes = ('1 7 20 27 30 31 32 33 34 36 39 40 41 43 44 45 46 47 48 49 51 52 53 54 55 56 57 58 60 61 62 63 64 65 66 81 82 84 86 90 91 92 93 94 95 98 211 212 213 216 218 220 221 222 223 224 225 226 227 228 229 230 231 232 233 234 235 236 237 238 239 240 241 242 243 244 245 246 247 248 249 250 251 252 253 254 255 256 257 258 260 261 262 263 264 265 266 267 268 269 290 291 297 298 299 350 351 352 353 354 355 356 357 358 359 370 371 372 373 374 375 376 377 378 380 381 382 383 385 386 387 389 420 421 423 500 501 502 503 504 505 506 507 508 509 590 591 592 593 594 595 596 597 598 599 670 672 673 674 675 676 677 678 679 680 681 682 683 685 686 687 688 689 690 691 692 850 852 853 855 856 880 886 960 961 962 963 964 965 966 967 968 970 971 972 973 974 975 976 977 992 993 994 995 996 998').split(' ');
const common = ['34','380','7','49','44','1','33','39','351','48','40','31','57','54','52','51','56','58','593','55','91','86','81'];
export const orderedCodes = [...common,...callingCodes.filter(code=>!common.includes(code))];
const exact = {34:9,380:9,7:10,1:10,33:9,351:9,48:9,52:10,57:10,56:9};
const grouping = {34:[3,3,3],380:[2,3,2,2],7:[3,3,2,2],1:[3,3,4],33:[1,2,2,2,2],44:[4,3,3],48:[3,3,3],351:[3,3,3]};
export function maxDigits(code) { return exact[code] || 15-code.length; }
export function validPhone(code,digits) {
  return callingCodes.includes(code) && /^\d+$/.test(digits) && (exact[code] ? digits.length===exact[code] : digits.length>=4 && digits.length+code.length>=7 && digits.length<=maxDigits(code));
}
export function formatPhone(code,digits) {
  const groups = grouping[code] || [3,3,3,3,3];
  let p=0; const result=[];
  for(const size of groups){const part=digits.slice(p,p+size); if(part)result.push(part); p+=size;}
  if(p<digits.length)result.push(digits.slice(p));
  return result.join(' ');
}
export function parseInternational(text) {
  const clean=text.trim();
  if(!/^(?:\+|00)[\d\s().-]+$/.test(clean))return null;
  const digits=clean.replace(/^(?:\+|00)/,'').replace(/\D/g,'');
  const code=callingCodes.find(c=>digits.startsWith(c));
  return code ? {code,digits:digits.slice(code.length)} : null;
}
