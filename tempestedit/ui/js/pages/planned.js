import { h, heading, icon } from '../dom.js';

export function show(root, section) {
  root.append(
    heading(section.title, 'Not available yet'),
    h('div', { class: 'grid grid-cols-2 lg:grid-cols-3 gap-gutter-md' },
      section.planned.map((name) => h('div', { class: 'card p-gutter-md flex items-center gap-gutter-sm text-dark-on-surface-variant' },
        icon('schedule', 'text-headline-md text-dark-outline'), h('span', { class: 'text-body-md' }, name)))));
}
