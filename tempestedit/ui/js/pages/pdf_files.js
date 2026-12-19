// What the tabs of PDF Tools know about the added files, and how they ask for passwords.

import { request, toast } from '../api.js';
import { checkbox, h, icon } from '../dom.js';
import { state } from '../state.js';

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
