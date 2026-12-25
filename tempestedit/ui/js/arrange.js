// Selecting, dragging and keyboard shortcuts for the cards of a Sequence.
// Cards are the children of `area` and carry their position in data-index.

import { PHONE } from './dom.js';

const typing = (element) => /^(INPUT|TEXTAREA|SELECT)$/.test(element.tagName) && element.type !== 'range';

/**
 * touched() is called before anything happens, selected() after a change of the selection,
 * edited() after a change of the list. remove() deletes the selection. With `several` a click adds to the
 * selection, as Ctrl does: a phone has no such key.
 * Returns a function that removes the shortcuts again.
 */
export function arrange(area, model, { touched = () => {}, selected, edited, remove, key = () => false, several = PHONE }) {
  let anchor = 0;
  let target = -1;

  area.addEventListener('click', (event) => {
    const index = Number(event.target.closest('[data-index]')?.dataset.index ?? -1);
    if (index < 0) return;
    touched();
    const { id } = model.items[index];
    if (event.shiftKey) {
      const [from, to] = [Math.min(anchor, index), Math.max(anchor, index)];
      model.selected = new Set(model.items.slice(from, to + 1).map((item) => item.id));
    } else {
      if (event.ctrlKey || several) {
        if (!model.selected.delete(id)) model.selected.add(id);
      } else {
        model.selected = new Set(model.selected.size === 1 && model.selected.has(id) ? [] : [id]);
      }
      anchor = index;
    }
    model.current = index;
    selected();
  });

  area.addEventListener('dragstart', (event) => {
    const index = Number(event.target.closest?.('[data-index]')?.dataset.index);
    touched();
    if (!model.selected.has(model.items[index].id)) model.selected = new Set([model.items[index].id]);
    model.current = index;
    event.dataTransfer.setData('text/plain', 'items');
    event.dataTransfer.effectAllowed = 'move';
  });
  area.addEventListener('dragover', (event) => {
    const over = event.target.closest('[data-index]');
    if (!over || event.dataTransfer.types.includes('Files')) return;
    event.preventDefault();
    const box = over.getBoundingClientRect();
    const after = event.clientX > box.left + box.width / 2;
    target = Number(over.dataset.index) + (after ? 1 : 0);
    area.querySelectorAll('[data-drop]').forEach((element) => element.removeAttribute('data-drop'));
    over.dataset.drop = after ? 'after' : 'before';
  });
  area.addEventListener('dragend', () => {
    if (target >= 0) model.move(target);
    target = -1;
    edited();
  });

  function pressed(event) {
    if (typing(event.target)) return;
    if (key(event)) { /* the page has a use of its own for this key */ }
    else if (event.key === 'Delete') remove();
    else if (event.ctrlKey && event.key === 'z') { model.undo(); edited(); }
    else if (event.ctrlKey && event.key === 'd') { model.duplicate(); edited(); }
    else if (event.ctrlKey && event.key === 'a') { model.selected = new Set(model.items.map((item) => item.id)); selected(); }
    else if (event.key === 'Escape') { model.selected.clear(); selected(); }
    else return;
    event.preventDefault();
  }
  document.addEventListener('keydown', pressed);
  return () => document.removeEventListener('keydown', pressed);
}
