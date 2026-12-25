// The queue: every job with its files.

import { request } from '../api.js';
import { button, change, empty, h, heading, iconButton, PHONE, plural, size } from '../dom.js';
import { nameForm, presetList } from '../presets.js';
import { listen, state } from '../state.js';

const LOOK = {
  running: ['Running', 'status-accent-text'], queued: ['Queued', 'text-dark-on-surface-variant'],
  done: ['Done', 'text-status-complete'], failed: ['Failed', 'text-status-error'],
  cancelled: ['Cancelled', 'text-status-paused'],
};
const SHOWN = 200;
const expanded = new Set();
const isActive = (job) => ['queued', 'running'].includes(job.state);

function facts(job) {
  const parts = [`${job.done} / ${job.items.length} finished`];
  if (job.failed) parts.push(`${job.failed} failed`);
  if (job.done) parts.push(`${size(job.before)} → ${size(job.after)} · ${change(job.before, job.after)}`);
  return parts.join(' · ');
}

const fileRow = (item) => h('div', { class: 'flex items-center gap-gutter-md font-mono text-mono-sm' },
  h('span', { class: 'flex-1 min-w-0 truncate' }, item.name),
  h('span', { class: `${LOOK[item.state][1]} truncate max-w-[60%]`, title: item.error || null },
    item.error || (item.state === 'done' ? `${size(item.before)} → ${size(item.after)}` : LOOK[item.state][0].toLowerCase())));

function card(job, draw, naming, startNaming) {
  const active = isActive(job);
  const [text, color] = LOOK[job.state];
  const open = expanded.has(job.id);
  const reason = !open && job.items.find((item) => item.error)?.error;
  const name = job.items.length === 1 ? job.items[0].name : plural(job.items.length, 'file');
  const toggle = () => {
    if (open) expanded.delete(job.id); else expanded.add(job.id);
    draw();
  };
  return h('article', { 'data-job': job.id, class: `card p-gutter-md flex flex-col gap-gutter-sm ${active ? '!border-status-downloading/40' : ''}` },
    h('div', { class: 'flex items-center justify-between gap-gutter-md' },
      h('button', { type: 'button', class: 'flex-1 min-w-0 text-left', 'aria-expanded': String(open), title: 'Show files', onclick: toggle },
        h('span', { class: 'font-title text-title-md text-dark-on-surface block truncate' }, `${job.title}: ${name} → ${job.summary}`),
        h('span', { class: `font-mono text-mono-sm tabular-nums ${color}` }, facts(job)),
        reason && h('span', { class: 'text-body-sm text-status-error block' }, reason)),
      h('span', { class: `chip ${color}` }, text),
      h('div', { class: 'flex gap-gutter-xs' },
        job.done > 0 && iconButton(PHONE ? 'open_in_new' : 'folder_open', PHONE ? 'Open' : 'Show in folder', () => request('show_output', job.id)),
        PHONE && job.done > 0 && iconButton('share', 'Share', () => request('share_output', job.id)),
        job.reusable && iconButton('bookmark_add', 'Save as preset', () => startNaming(job.id)),
        ['failed', 'cancelled'].includes(job.state) && iconButton('refresh', 'Run unfinished files again', () => request('retry', job.id)),
        active ? iconButton('cancel', 'Cancel', () => request('cancel', job.id))
          : iconButton('delete', 'Remove from list', () => request('remove', job.id)))),
    naming?.id === job.id && naming.form,
    active && h('div', { class: 'h-1.5 rounded-full bg-dark-surface-container-highest overflow-hidden', role: 'progressbar', 'aria-valuenow': Math.round(job.progress * 100) },
      h('div', { class: 'h-full rounded-full bg-status-downloading', style: `width:${job.progress * 100}%` })),
    open && h('div', { class: 'flex flex-col gap-gutter-xs border-t border-dark-outline-variant/40 pt-gutter-sm max-h-80 overflow-y-auto', 'data-files': true },
      job.items.slice(0, SHOWN).map(fileRow),
      job.items.length > SHOWN && h('p', { class: 'caption' }, `and ${job.items.length - SHOWN} more`)));
}

export function show(root, section, open) {
  const find = (id, rest) => root.querySelector(`[data-job="${id}"] ${rest}`);

  const list = h('div', { class: 'flex flex-col gap-gutter-lg' });
  const presets = presetList();
  root.append(list, presets.element);
  let naming = null; // the form stays the same element while the list is rebuilt
  function name(id) {
    naming = { id, form: nameForm(async (text) => { const saved = await request('preset_save', id, text); if (saved) presets.load(); return saved; },
      () => { naming = null; draw(); }) };
    draw();
  }

  function draw() {
    // The list is rebuilt while jobs run, so focus and scroll positions are carried over.
    const focus = document.activeElement;
    const job = focus?.closest?.('[data-job]')?.dataset.job;
    const focusTitle = focus?.title;
    const scrolled = [...root.querySelectorAll('[data-files]')].map((e) => [e.closest('[data-job]').dataset.job, e.scrollTop]);
    const typing = naming?.form.contains(focus) && focus;
    const active = state.jobs.filter(isActive);
    const running = active.length;
    const files = active.flatMap((entry) => entry.items);
    const all = files.reduce((sum, item) => sum + (['queued', 'running'].includes(item.state) ? item.progress : 1), 0) / (files.length || 1);
    list.replaceChildren(...[
      heading(section.title, state.jobs.length ? `${plural(state.jobs.length, 'job')} · ${running} active · ${state.settings.parallel} files at a time` : 'What TempestEdit is working on, and what is finished',
        button('Open Output Folder', () => request('open_output_dir')),
        state.jobs.length > running && button('Clear Finished', () => request('clear_finished'))),
      running > 0 && h('section', { class: 'card p-gutter-md flex flex-col gap-gutter-sm' },
        h('div', { class: 'flex justify-between font-mono text-mono-sm tabular-nums' }, h('span', {}, `${files.filter((item) => !['queued', 'running'].includes(item.state)).length} / ${plural(files.length, 'file')} of all active jobs`), h('span', {}, `${Math.floor(all * 100)}%`)),
        h('div', { class: 'h-1.5 rounded-full bg-dark-surface-container-highest overflow-hidden', role: 'progressbar', 'aria-label': 'Overall progress', 'aria-valuenow': Math.round(all * 100) },
          h('div', { class: 'h-full rounded-full bg-status-downloading', style: `width:${all * 100}%` }))),
      state.jobs.length ? h('section', { class: 'flex flex-col gap-gutter-sm' }, state.jobs.map((entry) => card(entry, draw, naming, name)))
        : empty('layers', 'Whenever you save or convert something, its progress appears here.', button('Go to Home', () => open('home'), true))].filter(Boolean));
    for (const [id, top] of scrolled) {
      const files = find(id, '[data-files]');
      if (files) files.scrollTop = top;
    }
    if (typing) typing.focus();
    else if (job && focusTitle) find(job, `[title="${focusTitle}"]`)?.focus();
  }

  draw();
  return listen((what) => { if (what === 'files') presets.draw(); else draw(); });
}
