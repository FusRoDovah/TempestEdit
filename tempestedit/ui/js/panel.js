// The options beside a file. Every editor uses the same pattern, so that nobody has to search through menus:
// a bar with one button for each topic, the few options of the chosen topic, and at most one "More options" below them.

import { button, h, icon, PHONE } from './dom.js';

const opened = new Set(); // what is unfolded, for all pages
const same = (one, other) => (one && typeof one === 'object' ? JSON.stringify(one) === JSON.stringify(other) : String(one ?? '') === String(other ?? ''));

/** Something that few people need, behind one quiet line. `id` remembers whether it is open. */
export function fold(id, title, ...children) {
  const element = h('details', { class: 'border-t border-dark-outline-variant/40 pt-gutter-sm', open: opened.has(id),
    ontoggle: () => { if (element.open) opened.add(id); else opened.delete(id); } },
  h('summary', { class: 'flex items-center justify-between cursor-pointer list-none text-btn text-dark-on-surface-variant hover:text-dark-on-surface' },
    h('span', { class: 'flex items-center gap-gutter-sm' }, title, h('span', { class: 'dot', hidden: true })),
    icon('expand_more', 'text-headline-md chevron')),
  h('div', { class: 'flex flex-col gap-gutter-md pt-gutter-md' }, ...children));
  return element;
}

/** The bar: choices are [id, icon, name]. */
export function tileBar(choices, value, choose) {
  const bar = h('div', { class: 'tiles', role: 'group' },
  choices.map(([id, symbol, name]) => h('button', { type: 'button', class: 'tile', 'data-tile': id, 'aria-pressed': String(id === value), onclick: (event) => {
    choose(id);
    if (!event.detail) document.querySelector(`.tiles [data-tile="${id}"]`)?.focus(); // pressed with the keyboard, and drawn again
  } },
    icon(symbol, 'text-headline-md'), h('span', {}, name), h('span', { class: 'dot absolute top-1.5 right-1.5', hidden: true, title: 'Changed' }))));
  // On the phone the bar is one line that can be pushed, and the chosen topic has to be in sight.
  if (PHONE) requestAnimationFrame(() => { const tile = bar.querySelector('[aria-pressed="true"]'); if (tile) bar.scrollLeft = tile.offsetLeft - (bar.clientWidth - tile.offsetWidth) / 2; });
  return bar;
}

/**
 * tiles: { id, icon, name, title, keys, marks, content, changed, reset }
 *   content()  returns [the options, the ones under "More options"]
 *   keys       the options that "Reset" sets back; marks are those of them that make a difference when changed
 *   changed()  for topics that are more than options
 *   reset()    called after setting back
 * context: { options, base, set(key, value, redraw), tile, show(id) }; base holds the values without changes.
 */
export function tilePanel(tiles, { options, base, set, tile, show }) {
  const current = tiles.find((entry) => entry.id === tile) ?? tiles[0];
  const differs = (keys = []) => keys.some((key) => !same(options[key], base[key]));
  const changed = (entry) => entry.changed?.() ?? differs(entry.marks ?? entry.keys);
  const [main, more = []] = current.content().map((part) => part.flat().filter(Boolean));
  const bar = tileBar(tiles.map((entry) => [entry.id, entry.icon, entry.name]), current.id, show);
  const reset = button('Reset', () => {
    for (const key of current.keys) options[key] = structuredClone(base[key]);
    current.reset?.();
    set(current.keys[0], options[current.keys[0]], true);
  });
  reset.classList.add('!py-gutter-xs');
  const rest = more.length > 0 && fold(`more:${current.id}`, 'More options', ...more);

  function mark() {
    tiles.forEach((entry, index) => { bar.children[index].querySelector('.dot').hidden = !changed(entry); });
    reset.hidden = !current.keys || !changed(current);
  }
  mark();
  // Sliders and fields do not draw the panel again, so it looks at them itself.
  return h('div', { class: 'flex flex-col gap-gutter-md', oninput: mark, onchange: mark }, bar,
    h('div', { class: 'flex items-center justify-between min-h-8' }, h('h2', { class: 'font-title text-title-md' }, current.title ?? current.name), reset),
    ...main, rest);
}

/** A text field whose other options appear with the first letter. */
export function textAnd(label, value, change, ...others) {
  const rest = h('div', { class: 'flex flex-col gap-gutter-md', hidden: !value }, ...others.flat().filter(Boolean));
  return [h('label', { class: 'flex flex-col gap-gutter-xs' }, h('span', { class: 'caption' }, label),
    h('textarea', { class: 'field', rows: 2, maxlength: 500, value, oninput: (event) => { rest.hidden = !event.target.value; change(event.target.value); } })), rest];
}
