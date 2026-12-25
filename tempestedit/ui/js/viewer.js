// The pages of a document or book, before and after a conversion, and the list of files next to it.

import { call } from './api.js';
import { change, h, icon, iconButton, size } from './dom.js';
import { tabs } from './edits.js';
import { removeFiles } from './state.js';

/**
 * operation: whose result is shown. options(): its current options. compare: offer the result.
 * load(side, page) can get the pages from somewhere else. Returns { element, show(), later(), side(), stop() }.
 */
export function viewer({ file, operation, options, compare, program,
  load = (side, page) => call('document_view', operation, file.path, { ...options() }, side, page) }) {
  let alive = true;
  let page = 0;
  let count = 1;
  let asked = 0;
  let delay = 0;
  let side = 'original';
  const sides = h('div');
  const position = h('span', { class: 'caption tabular-nums' });
  const picture = h('img', { class: 'max-w-full max-h-full object-contain', alt: 'Page', hidden: true });
  const text = h('pre', { class: 'w-full h-full overflow-auto p-gutter-md font-mono text-mono-sm whitespace-pre-wrap text-dark-on-surface', hidden: true });
  const problem = h('p', { class: 'text-body-md text-dark-on-surface-variant text-center px-gutter-lg' }, 'Creating preview…');
  const about = h('span', { class: 'font-mono text-mono-sm tabular-nums min-h-4' });

  function say(message) {
    picture.hidden = text.hidden = true;
    problem.hidden = false;
    problem.textContent = message;
  }

  /** The last request wins; Python stops working on the ones before. */
  async function show() {
    const mine = ++asked;
    const current = () => alive && mine === asked;
    const waiting = setTimeout(() => { if (current()) say('Creating preview…'); }, 600);
    try {
      const shown = await load(side, page);
      if (!current()) return;
      if (shown.missing) throw new Error(`A preview is possible as soon as ${program} is there.`);
      count = shown.count;
      page = Math.min(page, count - 1);
      picture.hidden = !shown.url;
      text.hidden = shown.text === undefined;
      problem.hidden = true;
      if (shown.url) picture.src = shown.url;
      else { text.textContent = shown.text; text.scrollTop = 0; }
      about.textContent = side === 'result' ? `${size(file.size)} → ${size(shown.size)} · ${change(file.size, shown.size)}` : '';
    } catch (error) {
      if (!current()) return;
      count = 1;
      say(error.message);
      about.textContent = '';
    } finally {
      clearTimeout(waiting);
    }
    draw();
  }

  function draw() {
    position.textContent = `${page + 1} / ${count}`;
    if (compare) sides.replaceChildren(tabs([['original', 'Original'], ['result', 'Result']], side, (name) => { side = name; page = 0; draw(); show(); }));
  }
  const turn = (step) => () => {
    const next = Math.min(count - 1, Math.max(0, page + step));
    if (next === page) return;
    page = next;
    draw();
    show();
  };

  draw();
  show();
  return {
    element: h('div', { class: 'card p-gutter-lg flex flex-col gap-gutter-md' },
      h('div', { class: 'flex items-center justify-between gap-gutter-md' }, sides,
        h('div', { class: 'flex items-center gap-gutter-sm ml-auto' }, iconButton('chevron_left', 'Previous page', turn(-1)), position, iconButton('chevron_right', 'Next page', turn(1)))),
      h('div', { class: 'stage h-[520px] rounded-lg bg-dark-surface-container-lowest border border-dark-outline-variant/40 flex items-center justify-center overflow-hidden p-gutter-sm' }, picture, text, problem),
      compare && about),
    show,
    side: () => side,
    later() {
      clearTimeout(delay);
      delay = setTimeout(show, 500);
    },
    stop() {
      alive = false;
      clearTimeout(delay);
    },
  };
}

/** One file in the list. before and after are more elements around its name. */
export const fileRow = (entry, name, active, choose, before, ...after) =>
  h('div', { class: `flex items-center gap-gutter-sm px-gutter-sm rounded-lg border ${active ? 'border-status-downloading/50 bg-dark-secondary-container/60' : 'border-transparent bg-dark-surface-container-low'}` },
    before,
    h('button', { type: 'button', class: 'flex-1 min-w-0 flex items-center gap-gutter-sm py-gutter-sm text-left', title: entry.path, onclick: () => { if (!active) choose(entry); } },
      icon(name, 'text-headline-md text-dark-outline'),
      h('span', { class: 'flex-1 truncate text-body-sm' }, entry.name),
      h('span', { class: 'caption tabular-nums' }, `${entry.format.toUpperCase()} · ${size(entry.size)}`)),
    ...after,
    iconButton('close', `Remove ${entry.name}`, () => removeFiles([entry.path])));

/** Preview and files on the left, options on the right. */
export const workplace = (preview, rows, panel) => h('section', { class: 'workspace grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start' },
  h('div', { class: 'lg:col-span-7 flex flex-col gap-gutter-md min-w-0' }, preview,
    h('div', { class: 'late card p-gutter-md flex flex-col gap-gutter-xs max-h-64 overflow-y-auto' }, rows)),
  panel);
