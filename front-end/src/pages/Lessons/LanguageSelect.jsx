import { useEffect, useId, useRef, useState } from 'react';

// A listbox in the style of the header language menu.
export default function LanguageSelect({ label, value, options, onChange, placeholder, error, field, disabled }) {
  const [open, setOpen] = useState(false);
  const root = useRef(null);
  const trigger = useRef(null);
  const list = useRef(null);
  const id = useId();
  const chosen = options.find(o => o.value === value);

  useEffect(() => {
    if (!open) return;
    (list.current.querySelector('[aria-selected=true]') || list.current.firstChild)?.focus({ preventScroll: true });
    const selected = list.current.querySelector('[aria-selected=true]');
    if (selected) list.current.scrollTop = selected.offsetTop - list.current.clientHeight / 2;
    function outside(event) {
      if (!root.current?.contains(event.target)) setOpen(false);
    }
    document.addEventListener('pointerdown', outside);
    document.addEventListener('focusin', outside);
    return () => {
      document.removeEventListener('pointerdown', outside);
      document.removeEventListener('focusin', outside);
    };
  }, [open]);

  function close() { setOpen(false); trigger.current.focus(); }
  function keys(event) {
    // Escape closes only this list, never the dialog around it.
    if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close(); return; }
    const items = [...list.current.children];
    const at = items.indexOf(document.activeElement);
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: items.length - 1 }[event.key];
    if (to === undefined) return;
    event.preventDefault();
    items[(to + items.length) % items.length].focus();
  }

  return <div className="lesson-select" ref={root}>
    <span id={id + 'label'} className="lesson-select-label">{label}</span>
    <button type="button" ref={trigger} className="lesson-select-trigger" aria-haspopup="listbox" aria-expanded={open}
      data-field={field} data-empty={!chosen || undefined} disabled={disabled}
      aria-invalid={error ? true : undefined} aria-describedby={error ? id + 'error' : undefined}
      aria-controls={open ? id : undefined} aria-labelledby={`${id}label ${id}value`} onClick={() => setOpen(v => !v)}
      onKeyDown={event => { if (!open && ['ArrowDown', 'ArrowUp'].includes(event.key)) { event.preventDefault(); setOpen(true); } }}>
      <span id={id + 'value'}>{chosen?.name || placeholder}</span>
      <svg aria-hidden="true" width="13" height="9" viewBox="0 0 12 8" fill="none" stroke="currentColor" strokeWidth="1.8"><path d="M1 1.5l5 5 5-5" /></svg>
    </button>
    {open && <div id={id} ref={list} role="listbox" aria-labelledby={id + 'label'} className="lesson-select-list" onKeyDown={keys}>
      {options.map(o => <button key={o.value} type="button" role="option" tabIndex={-1} aria-selected={o.value === value}
        onClick={() => { close(); if (o.value !== value) onChange(o.value); }}>{o.name}</button>)}
    </div>}
    {error && <small id={id + 'error'} role="alert" className="it-input-error">{error}</small>}
  </div>;
}
