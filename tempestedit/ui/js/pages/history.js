// The searchable list of everything that was processed.

import { request, started } from '../api.js';
import { button, change, empty, h, heading, iconButton, PHONE, size } from '../dom.js';
import { nameForm } from '../presets.js';
import { listen } from '../state.js';

const when = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });
const fileName = (path) => path.split(/[\\/]/).pop();

export function show(root) {
  let text = '';
  let timer = 0;
  let round = 0;
  let sure = 0;
  const list = h('section', { class: 'flex flex-col gap-gutter-sm' });

  const clear = button(PHONE ? 'Clear' : 'Clear History', async () => {
    if (!sure) { // asks by changing its own label, which goes back by itself
      clear.textContent = 'Really clear?';
      sure = setTimeout(() => { sure = 0; clear.textContent = PHONE ? 'Clear' : 'Clear History'; }, 4000);
      return;
    }
    clearTimeout(sure);
    sure = 0;
    clear.textContent = PHONE ? 'Clear' : 'Clear History';
    await request('history_clear');
    load();
  });

  async function repeat(entry) {
    if (await request('history_repeat', entry.id) !== undefined) started('your file again');
  }

  async function remove(entry) {
    await request('history_remove', entry.id);
    load();
  }

  function name(entry, event) {
    const card = event.currentTarget.closest('article');
    if (card.nextElementSibling?.tagName === 'FORM') return;
    const form = nameForm((text) => request('preset_from_history', entry.id, text), () => form.remove());
    card.after(form);
  }

  const row = (entry) => h('article', { class: 'entry card p-gutter-md flex items-center gap-gutter-md' },
    h('div', { class: 'flex-1 min-w-0' },
      h('span', { class: 'font-title text-title-md block truncate', title: entry.source },
        fileName(entry.source), entry.output && ` → ${fileName(entry.output)}`),
      h('span', { class: 'caption block truncate' }, `${when.format(entry.finished * 1000)} · ${entry.title} · ${entry.summary}`),
      entry.error && h('span', { class: 'font-mono text-mono-sm text-status-error block truncate', title: entry.error }, entry.error)),
    h('div', { class: 'text-right font-mono text-mono-sm tabular-nums shrink-0' },
      h('span', { class: 'block' }, [entry.in_format, entry.out_format].filter(Boolean).join(' → ').toUpperCase()),
      entry.status === 'done'
        ? h('span', { class: 'text-status-complete' }, `${size(entry.before)} → ${size(entry.after)} · ${change(entry.before, entry.after)}`)
        : h('span', { class: 'text-status-error' }, 'Failed')),
    h('div', { class: 'flex gap-gutter-xs' },
      entry.output && iconButton('open_in_new', 'Open output', () => request('history_open', entry.id)),
      entry.output && iconButton(PHONE ? 'share' : 'folder_open', PHONE ? 'Share' : 'Show in folder', () => request('history_show', entry.id)),
      entry.reusable && iconButton('bookmark_add', 'Save as preset', (event) => name(entry, event)),
      iconButton('replay', 'Repeat', () => repeat(entry)),
      iconButton('delete', 'Remove entry (files stay)', () => remove(entry))));

  async function load() {
    round += 1;
    const mine = round;
    const entries = await request('history', text);
    if (!entries || mine !== round) return;
    list.replaceChildren(...(entries.length ? entries.map(row)
      : [empty('history', text ? 'Nothing found' : 'Finished files are listed here.')]));
  }

  const later = (delay) => { clearTimeout(timer); timer = setTimeout(load, delay); };
  root.append(heading('History', 'The newest 200 matches are shown',
    h('input', { type: 'search', class: 'field !w-72', placeholder: 'Search file, folder or format', 'aria-label': 'Search history',
      oninput: (event) => { text = event.target.value; later(200); } }), clear), list);
  load();
  const stop = listen((what) => { if (what === 'jobs' && !list.querySelector('form')) later(300); });
  return () => { clearTimeout(timer); clearTimeout(sure); stop(); };
}
