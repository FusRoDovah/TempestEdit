// Small helpers to build elements. Text always goes in as text, so file names cannot inject HTML.

/** In the Android app, see phone.js. What the phone cannot do is left out. */
export const PHONE = globalThis.document?.documentElement.classList.contains('phone') ?? false;

/** Instructions for the mouse, in the words for a finger. */
export const touch = (text) => (PHONE ? text.replace(/\bClick\b/g, 'Tap').replace(/\bclick\b/g, 'tap').replace('the mouse or a pen', 'your finger')
  .replace('the mouse', 'your finger').replace('this computer', 'this phone').replace(' Press Tab to get to the next one.', '') : text);

export function h(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith('on')) element.addEventListener(key.slice(2), value);
    else if (key === 'value' || key === 'checked') element[key] = value;
    else element.setAttribute(key, value === true ? '' : value);
  }
  element.append(...children.flat().filter((child) => child !== null && child !== undefined && child !== false));
  return element;
}

export const icon = (name, style = '') =>
  h('span', { class: `material-symbols-outlined ${style}`, 'aria-hidden': 'true' }, name);

export const iconButton = (name, label, onclick) =>
  h('button', { type: 'button', class: 'btn btn-icon', title: label, 'aria-label': label, onclick },
    icon(name, 'text-title-md'));

export const button = (label, onclick, primary = false) =>
  h('button', { type: 'button', class: primary ? 'btn btn-primary' : 'btn', onclick }, label);

export function heading(title, subtitle, ...actions) {
  return h('div', { class: 'flex flex-wrap items-center justify-between gap-gutter-md' },
    h('div', { class: 'min-w-0' },
      h('h1', { class: 'font-headline text-headline-lg text-dark-on-surface' }, title),
      h('p', { class: 'caption truncate' }, subtitle)),
    h('div', { class: 'flex items-center gap-gutter-sm' }, ...actions));
}

/** The buttons that finish the work of a panel. They stay in sight while its options scroll. */
export const actions = (...children) => h('div', { class: 'actions' }, ...children);

export const labelled = (text, control) =>
  h('label', { class: 'flex flex-col gap-gutter-xs' }, h('span', { class: 'caption' }, text), control);

export const select = (choices, value, onchange) => {
  const element = h('select', { class: 'field', onchange: (event) => onchange(event.target.value) },
    ...choices.map(([key, text]) => h('option', { value: key }, text)));
  element.value = value;
  return element;
};

export const checkbox = (text, checked, onchange) =>
  h('label', { class: 'flex items-center justify-between gap-gutter-md p-gutter-sm rounded-lg bg-dark-surface-container-low border border-dark-outline-variant/40' },
    h('span', { class: 'text-body-sm text-dark-on-surface' }, text),
    h('input', { type: 'checkbox', class: 'check', checked, onchange: (event) => onchange(event.target.checked) }));

export const empty = (name, text, ...more) =>
  h('div', { class: 'card p-gutter-xl flex flex-col items-center gap-gutter-md text-center' },
    icon(name, 'text-display-lg text-dark-outline'),
    h('p', { class: 'text-body-md text-dark-on-surface-variant' }, PHONE ? text.replace(/^Drop/, 'Add') : text), ...more);

export function size(bytes) {
  if (bytes === null || bytes === undefined) return '–';
  if (bytes < 1000) return `${bytes} B`;
  const units = ['KB', 'MB', 'GB', 'TB'];
  let value = bytes;
  let unit = -1;
  do { value /= 1000; unit += 1; } while (value >= 999.5 && unit < units.length - 1);
  return `${value < 10 ? value.toFixed(1) : Math.round(value)} ${units[unit]}`;
}

/** "−82%" or "+5%" */
export function change(before, after) {
  if (!before || after === null || after === undefined) return '';
  const percent = Math.round((after / before - 1) * 100);
  return percent > 0 ? `+${percent}%` : percent < 0 ? `−${-percent}%` : '±0%';
}

export const plural = (count, word) => `${count} ${word}${count === 1 ? '' : 's'}`;
