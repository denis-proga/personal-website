// Команды терминала и все его тексты. Сами команды английские (это терминал,
// и по ним не должно быть путаницы в разных языках), а пояснения к ним, ответы
// терминала и подсказки переводятся на все пять языков сайта.

// anim — какая анимация проигрывается у блока (см. ProjectConsole.jsx):
//   decrypt — «расшифровка» букв, words — текст проявляется по словам,
//   pop — плашки выскакивают по очереди, rise — мягкий подъём.
export const COMMANDS = [
  {
    key: 'title',
    cmd: 'cat title.txt',
    file: 'title.txt',
    aliases: ['title', 'name', 'cat title'],
    anim: 'decrypt',
  },
  {
    key: 'about',
    cmd: 'cat about.md',
    file: 'about.md',
    aliases: ['about', 'readme', 'description', 'cat about', 'cat readme.md', 'cat readme'],
    anim: 'words',
  },
  {
    key: 'stack',
    cmd: 'ls stack/',
    file: 'stack/',
    aliases: ['stack', 'ls', 'ls stack', 'tech', 'technologies'],
    anim: 'pop',
  },
  {
    key: 'facts',
    cmd: 'uptime',
    file: 'uptime',
    aliases: ['facts', 'stats', 'info', 'time'],
    anim: 'rise',
  },
  {
    key: 'links',
    cmd: 'open links',
    file: 'links',
    aliases: ['links', 'open', 'github', 'live', 'demo', 'open github', 'open live'],
    anim: 'rise',
  },
];

export const REVEAL_ALL = 'sudo reveal --all';

const ALL_ALIASES = ['sudo reveal --all', 'reveal --all', 'sudo reveal all', 'reveal all', 'all', 'show all'];
const HELP_ALIASES = ['help', '?', 'man', 'commands'];
const CLEAR_ALIASES = ['clear', 'cls'];

// "  Cat  Title.TXT " -> "cat title.txt"; "./links.sh", "$ ls" тоже понимаем
export function normalize(input) {
  return input
    .trim()
    .toLowerCase()
    .replace(/^[$>]\s*/, '')
    .replace(/^\.\//, '')
    .replace(/\s+/g, ' ');
}

// Что ввёл пользователь -> что делать. available — команды, для которых у
// проекта есть данные (нет стека — нет и команды stack).
export function matchCommand(input, available) {
  const n = normalize(input);
  if (!n) return { type: 'empty' };
  if (HELP_ALIASES.includes(n)) return { type: 'help' };
  if (CLEAR_ALIASES.includes(n)) return { type: 'clear' };
  if (ALL_ALIASES.includes(n)) return { type: 'all' };
  if (n === 'whoami') return { type: 'whoami' };

  const known = COMMANDS.find((c) => c.cmd === n || c.aliases.includes(n));
  if (known) {
    const def = available.find((c) => c.key === known.key);
    return def ? { type: 'command', def } : { type: 'missing', def: known };
  }
  return { type: 'unknown', text: input.trim() };
}

export const CONSOLE_UI = {
  ru: {
    bar: 'Терминал',
    showTerm: 'Показать терминал',
    hideTerm: 'Скрыть терминал',
    aria: 'Терминал: вводите команды, чтобы открыть содержимое страницы',
    placeholder: 'Введите команду…',
    hintLabel: 'Подсказка:',
    keys: 'Enter — выполнить · Tab — подставить',
    showAll: 'Показать всё',
    allDoneChip: 'Всё расшифровано',
    locked: 'зашифровано',
    desc: {
      title: 'название проекта',
      about: 'описание',
      stack: 'технологии',
      facts: 'время, как делали, заказчик',
      links: 'ссылки на код и на сайт',
    },
    descHelp: 'список команд',
    descAll: 'открыть всё сразу',
    descClear: 'очистить экран',
    boot: (n) => [
      `[!] Страница зашифрована. Файлов: ${n}.`,
      '[*] Вводите команды, чтобы расшифровать её.',
      '[i] Не знаете, что писать? Нажмите на подсказку ниже или просто Enter.',
    ],
    restored: '[i] Продолжаем с того места, где вы остановились.',
    reading: (f) => `[*] Чтение ${f} …`,
    unlocked: (f) => `[+] ${f} расшифрован`,
    already: (f) => `[i] ${f} уже расшифрован`,
    nothing: (f) => `[!] ${f}: здесь нечего показывать`,
    unknown: (c) => `bash: ${c}: команда не найдена`,
    unknownHint: '[i] Введите help или просто нажмите Enter.',
    helpTitle: '[i] Доступные команды:',
    allStart: '[*] Повышение прав…',
    allDone: '[+] Доступ открыт. Всё расшифровано.',
    allAlready: '[i] Всё уже расшифровано.',
    announce: (f) => `${f} расшифрован`,
  },
  uk: {
    bar: 'Термінал',
    showTerm: 'Показати термінал',
    hideTerm: 'Сховати термінал',
    aria: 'Термінал: вводьте команди, щоб відкрити вміст сторінки',
    placeholder: 'Введіть команду…',
    hintLabel: 'Підказка:',
    keys: 'Enter — виконати · Tab — підставити',
    showAll: 'Показати все',
    allDoneChip: 'Все розшифровано',
    locked: 'зашифровано',
    desc: {
      title: 'назва проєкту',
      about: 'опис',
      stack: 'технології',
      facts: 'час, як робили, замовник',
      links: 'посилання на код і на сайт',
    },
    descHelp: 'список команд',
    descAll: 'відкрити все одразу',
    descClear: 'очистити екран',
    boot: (n) => [
      `[!] Сторінку зашифровано. Файлів: ${n}.`,
      '[*] Вводьте команди, щоб розшифрувати її.',
      '[i] Не знаєте, що писати? Натисніть на підказку нижче або просто Enter.',
    ],
    restored: '[i] Продовжуємо з того місця, де ви зупинилися.',
    reading: (f) => `[*] Читання ${f} …`,
    unlocked: (f) => `[+] ${f} розшифровано`,
    already: (f) => `[i] ${f} уже розшифровано`,
    nothing: (f) => `[!] ${f}: тут нічого показувати`,
    unknown: (c) => `bash: ${c}: команду не знайдено`,
    unknownHint: '[i] Введіть help або просто натисніть Enter.',
    helpTitle: '[i] Доступні команди:',
    allStart: '[*] Підвищення прав…',
    allDone: '[+] Доступ відкрито. Все розшифровано.',
    allAlready: '[i] Все вже розшифровано.',
    announce: (f) => `${f} розшифровано`,
  },
  en: {
    bar: 'Terminal',
    showTerm: 'Show terminal',
    hideTerm: 'Hide terminal',
    aria: 'Terminal: type commands to unlock the page content',
    placeholder: 'Type a command…',
    hintLabel: 'Hint:',
    keys: 'Enter — run · Tab — autofill',
    showAll: 'Show all',
    allDoneChip: 'Everything decrypted',
    locked: 'encrypted',
    desc: {
      title: 'project title',
      about: 'description',
      stack: 'technologies',
      facts: 'time spent, how it was made, client',
      links: 'links to the code and the live site',
    },
    descHelp: 'list commands',
    descAll: 'unlock everything at once',
    descClear: 'clear the screen',
    boot: (n) => [
      `[!] This page is encrypted. Files: ${n}.`,
      '[*] Run commands to decrypt it.',
      '[i] Not sure what to type? Tap the hint below or just press Enter.',
    ],
    restored: '[i] Picking up where you left off.',
    reading: (f) => `[*] Reading ${f} …`,
    unlocked: (f) => `[+] ${f} decrypted`,
    already: (f) => `[i] ${f} is already decrypted`,
    nothing: (f) => `[!] ${f}: nothing to show here`,
    unknown: (c) => `bash: ${c}: command not found`,
    unknownHint: '[i] Type help or just press Enter.',
    helpTitle: '[i] Available commands:',
    allStart: '[*] Escalating privileges…',
    allDone: '[+] Access granted. Everything decrypted.',
    allAlready: '[i] Everything is already decrypted.',
    announce: (f) => `${f} decrypted`,
  },
  es: {
    bar: 'Terminal',
    showTerm: 'Mostrar terminal',
    hideTerm: 'Ocultar terminal',
    aria: 'Terminal: escribe comandos para abrir el contenido de la página',
    placeholder: 'Escribe un comando…',
    hintLabel: 'Pista:',
    keys: 'Enter — ejecutar · Tab — autocompletar',
    showAll: 'Mostrar todo',
    allDoneChip: 'Todo descifrado',
    locked: 'cifrado',
    desc: {
      title: 'título del proyecto',
      about: 'descripción',
      stack: 'tecnologías',
      facts: 'tiempo, cómo se hizo, cliente',
      links: 'enlaces al código y a la web',
    },
    descHelp: 'lista de comandos',
    descAll: 'abrirlo todo de una vez',
    descClear: 'limpiar la pantalla',
    boot: (n) => [
      `[!] Esta página está cifrada. Archivos: ${n}.`,
      '[*] Ejecuta comandos para descifrarla.',
      '[i] ¿No sabes qué escribir? Pulsa la pista de abajo o simplemente Enter.',
    ],
    restored: '[i] Continuamos donde lo dejaste.',
    reading: (f) => `[*] Leyendo ${f} …`,
    unlocked: (f) => `[+] ${f} descifrado`,
    already: (f) => `[i] ${f} ya está descifrado`,
    nothing: (f) => `[!] ${f}: aquí no hay nada que mostrar`,
    unknown: (c) => `bash: ${c}: orden no encontrada`,
    unknownHint: '[i] Escribe help o simplemente pulsa Enter.',
    helpTitle: '[i] Comandos disponibles:',
    allStart: '[*] Elevando privilegios…',
    allDone: '[+] Acceso concedido. Todo descifrado.',
    allAlready: '[i] Ya está todo descifrado.',
    announce: (f) => `${f} descifrado`,
  },
  de: {
    bar: 'Terminal',
    showTerm: 'Terminal anzeigen',
    hideTerm: 'Terminal ausblenden',
    aria: 'Terminal: Befehle eingeben, um den Seiteninhalt freizuschalten',
    placeholder: 'Befehl eingeben…',
    hintLabel: 'Tipp:',
    keys: 'Enter — ausführen · Tab — ergänzen',
    showAll: 'Alles zeigen',
    allDoneChip: 'Alles entschlüsselt',
    locked: 'verschlüsselt',
    desc: {
      title: 'Projekttitel',
      about: 'Beschreibung',
      stack: 'Technologien',
      facts: 'Zeitaufwand, Entstehung, Auftraggeber',
      links: 'Links zu Code und Live-Seite',
    },
    descHelp: 'Befehle anzeigen',
    descAll: 'alles auf einmal öffnen',
    descClear: 'Bildschirm leeren',
    boot: (n) => [
      `[!] Diese Seite ist verschlüsselt. Dateien: ${n}.`,
      '[*] Führe Befehle aus, um sie zu entschlüsseln.',
      '[i] Unsicher, was du tippen sollst? Tippe auf den Tipp unten oder drücke einfach Enter.',
    ],
    restored: '[i] Weiter dort, wo du aufgehört hast.',
    reading: (f) => `[*] Lese ${f} …`,
    unlocked: (f) => `[+] ${f} entschlüsselt`,
    already: (f) => `[i] ${f} ist bereits entschlüsselt`,
    nothing: (f) => `[!] ${f}: hier gibt es nichts zu zeigen`,
    unknown: (c) => `bash: ${c}: Befehl nicht gefunden`,
    unknownHint: '[i] Tippe help oder drücke einfach Enter.',
    helpTitle: '[i] Verfügbare Befehle:',
    allStart: '[*] Rechte werden erweitert…',
    allDone: '[+] Zugriff gewährt. Alles entschlüsselt.',
    allAlready: '[i] Alles ist bereits entschlüsselt.',
    announce: (f) => `${f} entschlüsselt`,
  },
};
