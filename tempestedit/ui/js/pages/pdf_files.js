// What the tabs of PDF Tools know about the added files, and how they ask for passwords.

import { request, toast } from '../api.js';
import { checkbox, h, icon, iconButton, plural, size } from '../dom.js';
import { removeFiles, state } from '../state.js';

// path -> what Python found out: { access, pages, title, encrypted, signed } or { problem }
export const known = new Map();

export const pdfs = () => state.files.filter((file) => file.kind === 'pdf');
export const about = (file) => known.get(file.path);

/** A card that asks for the password of a file. done() is called when it was right. */
export function passwordCard(file, done) {
  const restricted = about(file).access === 'restricted';
  const field = h('input', { type: 'password', class: 'field', 'aria-label': `Password for ${file.name}`, autocomplete: 'off' });
  async function unlock(event) {
    event.preventDefault();
    const right = await request('pdf_unlock', file.path, field.value);
    if (right === undefined) return;
    if (!right) {
      toast(restricted ? 'This is not the owner password' : 'Wrong password', true);
      field.select();
      return;
    }
    known.delete(file.path);
    done();
  }
  return h('form', { class: 'card p-gutter-md flex flex-wrap items-center gap-gutter-md', onsubmit: unlock },
    icon('lock', 'text-headline-lg text-status-paused'),
    h('div', { class: 'flex-1 min-w-0' },
      h('span', { class: 'font-title text-title-md block truncate' }, file.name),
      h('span', { class: 'text-body-sm text-dark-on-surface-variant' }, restricted
        ? 'The author does not allow changes. Enter the owner password to lift this.'
        : 'This file is protected. Enter its password to use it.')),
    h('div', { class: 'w-56' }, field),
    h('button', { type: 'submit', class: 'btn btn-primary' }, 'Unlock'));
}

/** A password field that can be made readable. */
export function passwordField(text, options, key) {
  const field = h('input', { type: 'password', class: 'field', value: options[key], autocomplete: 'off', 'aria-label': text,
    oninput: () => { options[key] = field.value; } });
  return h('div', { class: 'flex flex-col gap-gutter-xs' }, h('span', { class: 'caption' }, text), field,
    checkbox('Show', false, (shown) => { field.type = shown ? 'text' : 'password'; }));
}

let selected = null; // path of the file that the tabs show

/** The selected file, or the first one that can be used. */
export function currentFile() {
  const files = pdfs();
  const found = files.find((entry) => entry.path === selected) ?? files.find((entry) => about(entry).access === 'open') ?? files[0];
  selected = found.path;
  return found;
}

/** All files, to choose the one that is shown. */
export function fileList(changed) {
  const row = (entry) => {
    const { access, pages, problem: broken } = about(entry);
    return h('div', { class: `flex items-center gap-gutter-sm px-gutter-sm rounded-lg border ${entry.path === selected ? 'border-status-downloading/50 bg-dark-secondary-container/60' : 'border-transparent bg-dark-surface-container-low'}` },
      h('button', { type: 'button', class: 'flex-1 min-w-0 flex items-center gap-gutter-sm py-gutter-sm text-left', title: entry.path, onclick: () => { selected = entry.path; changed(); } },
        icon({ open: 'picture_as_pdf', broken: 'error' }[access] ?? 'lock', 'text-headline-md text-dark-outline'),
        h('span', { class: 'flex-1 truncate text-body-sm' }, entry.name),
        h('span', { class: 'caption tabular-nums' }, broken ? 'damaged' : `${pages.length ? `${plural(pages.length, 'page')} · ` : ''}${size(entry.size)}`)),
      iconButton('close', `Remove ${entry.name}`, () => removeFiles([entry.path])));
  };
  return h('div', { class: 'late card p-gutter-md flex flex-col gap-gutter-xs max-h-64 overflow-y-auto' }, pdfs().map(row));
}

/**
 * A tab that works directly on the pages of one file. build(file, info) returns { element, stop() }
 * and is only called if usable(file) is true; otherwise the password is asked for.
 */
export function withFile(root, { changed }, build, usable) {
  const file = currentFile();
  const info = about(file);
  let built = null;
  if (info.problem) root.append(h('p', { class: 'card p-gutter-md text-body-md text-status-error' }, `${file.name}: ${info.problem}`));
  else if (!usable(file) || !info.pages.length) root.append(passwordCard(file, changed));
  else {
    built = build(file, info);
    root.append(h('section', { class: 'grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start' }, built.element));
  }
  if (pdfs().length > 1) root.append(fileList(changed));
  return () => built?.stop();
}
