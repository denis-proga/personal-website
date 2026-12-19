import { useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

const languages = [
  { value: 'ru', code: 'RU', title: 'Русский' },
  { value: 'uk', code: 'UA', title: 'Українська' },
  { value: 'en', code: 'EN', title: 'English' },
  { value: 'es', code: 'ES', title: 'Español' },
  { value: 'de', code: 'DE', title: 'Deutsch' },
];

export default function LanguageMenu() {
  const { t, i18n } = useTranslation();
  const selected = languages.find(l => l.value === i18n.resolvedLanguage) || languages[2];
  const [open, setOpen] = useState(false);
  const root = useRef(null);
  const trigger = useRef(null);
  const menuId = useId();

  useEffect(() => {
    if (!open) return;
    function outside(event) {
      if (!root.current?.contains(event.target)) setOpen(false);
    }
    function escape(event) {
      if (event.key === 'Escape') {
        event.preventDefault();
        setOpen(false);
        trigger.current?.focus();
      }
    }
    document.addEventListener('pointerdown', outside);
    document.addEventListener('focusin', outside);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('pointerdown', outside);
      document.removeEventListener('focusin', outside);
      document.removeEventListener('keydown', escape);
    };
  }, [open]);

  function choose(value) {
    setOpen(false);
    trigger.current?.focus();
    if (value !== selected.value) i18n.changeLanguage(value);
  }

  return <div className="it-language" ref={root}>
    <button className="it-lang-trigger" type="button" ref={trigger}
      aria-label={t('it.siteLanguage') + ': ' + selected.title}
      aria-expanded={open} aria-controls={menuId} onClick={() => setOpen(v => !v)}>
      <span>{selected.code}</span><span className="it-lang-caret" aria-hidden="true">⌄</span>
    </button>
    <div id={menuId} className="it-language-menu" role="group" aria-label={t('it.siteLanguage')} hidden={!open}>
      {languages.map(({ value, code, title }) => <button key={value} type="button" lang={value}
        aria-current={value === selected.value ? 'true' : undefined} onClick={() => choose(value)}>
        <span className="it-lang-code" aria-hidden="true">{code}</span>
        <span>{title}</span>
        <span aria-hidden="true">{value === selected.value ? '✓' : ''}</span>
      </button>)}
    </div>
  </div>;
}
