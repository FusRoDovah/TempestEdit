// One large page of a PDF with a layer on top, for everything that is done directly on the page.

import { call } from '../api.js';
import { h, iconButton } from '../dom.js';

let zoom = 1; // 1 shows the whole page
const places = new Map(); // path -> the page that was shown last

/**
 * load(page) returns { url, ... }; drawn(result) is called with it as soon as it is shown.
 * turned(page) is called when another page is chosen. Returns { bar, frame, layer, page, go(), refresh(), later(), stop() }.
 */
export function pageView(file, info, { load, drawn = () => {}, turned = () => {} }) {
  let alive = true;
  let busy = false;
  let again = false;
  let timer = 0;
  let page = Math.min(places.get(file.path) ?? 0, info.pages.length - 1);
  const picture = h('img', { class: 'absolute inset-0 w-full h-full select-none', alt: 'Page', draggable: 'false', hidden: true });
  const layer = h('div', { class: 'absolute inset-0' });
  const sheet = h('div', { class: 'relative mx-auto bg-dark-surface-container-high shrink-0' }, picture, layer);
  const problem = h('p', { class: 'text-body-md text-status-error text-center', hidden: true });
  const frame = h('div', { class: 'reader h-[72vh] min-h-[420px] overflow-auto rounded-lg bg-dark-surface-container-lowest border border-dark-outline-variant/40 p-gutter-md' }, sheet);
  const position = h('input', { type: 'text', inputmode: 'numeric', class: 'field !w-14 text-center tabular-nums', 'aria-label': 'Page',
    onchange: () => view.go(Math.round(Number(position.value)) - 1 || 0) });
  const scale = h('span', { class: 'caption tabular-nums w-12 text-center' });

  function arrange() {
    const [width, height] = info.pages[page];
    const space = [frame.clientWidth - 34, frame.clientHeight - 34];
    if (space[0] <= 0) return;
    const fitting = Math.min(space[0], (space[1] * width) / height);
    sheet.style.width = `${fitting * zoom}px`;
    sheet.style.height = `${(fitting * zoom * height) / width}px`;
    sheet.style.setProperty('--point', `${(fitting * zoom) / width}px`); // one point of the page
    scale.textContent = `${Math.round(zoom * 100)}%`;
    position.value = page + 1;
  }

  function magnify(factor, event) {
    const before = zoom;
    zoom = Math.min(8, Math.max(0.5, Math.round(zoom * factor * 100) / 100));
    if (Math.abs(zoom - 1) < 0.06) zoom = 1;
    const area = frame.getBoundingClientRect();
    const [x, y] = event ? [event.clientX - area.left, event.clientY - area.top] : [area.width / 2, area.height / 2];
    const [left, top] = [frame.scrollLeft + x, frame.scrollTop + y];
    arrange();
    frame.scrollTo((left * zoom) / before - x, (top * zoom) / before - y);
  }
  frame.addEventListener('wheel', (event) => {
    if (!event.ctrlKey) return;
    event.preventDefault();
    magnify(event.deltaY < 0 ? 1.2 : 1 / 1.2, event);
  }, { passive: false });

  const view = {
    frame,
    layer,
    problem,
    bar: h('div', { class: 'flex items-center gap-gutter-xs ml-auto' },
      iconButton('zoom_out', 'Smaller', () => magnify(1 / 1.25)), scale, iconButton('zoom_in', 'Larger (Ctrl + mouse wheel)', () => magnify(1.25)),
      h('span', { class: 'w-gutter-sm' }),
      iconButton('chevron_left', 'Previous page', () => view.go(page - 1)), position,
      h('span', { class: 'caption tabular-nums' }, `/ ${info.pages.length}`), iconButton('chevron_right', 'Next page', () => view.go(page + 1))),
    get page() { return page; },
    go(wanted) {
      const next = Math.min(info.pages.length - 1, Math.max(0, wanted));
      position.value = next + 1;
      if (next === page) return;
      page = next;
      places.set(file.path, page);
      picture.hidden = true;
      frame.scrollTo(0, 0);
      arrange();
      turned(page);
      view.refresh();
    },
    /** Only one picture at a time; the last change wins. */
    async refresh() {
      clearTimeout(timer);
      if (busy) { again = true; return; }
      busy = true;
      do {
        again = false;
        const wanted = page;
        try {
          const shown = await load(wanted);
          if (!alive) return;
          if (again || wanted !== page) { again = true; continue; }
          picture.src = shown.url;
          picture.hidden = false;
          problem.hidden = true;
          drawn(shown);
        } catch (error) {
          if (!alive) return;
          if (again) continue;
          problem.textContent = error.message;
          problem.hidden = false;
          drawn(null);
        }
      } while (again);
      busy = false;
    },
    later(delay = 250) {
      clearTimeout(timer);
      timer = setTimeout(view.refresh, delay);
    },
    stop() {
      alive = false;
      clearTimeout(timer);
      sizes.disconnect();
    },
  };
  const sizes = new ResizeObserver(arrange);
  sizes.observe(frame);
  return view;
}

export const plainPage = (file) => async (page) => ({ url: await call('pdf_page', file.path, page) });

export const place = (element, [left, top, right, bottom]) =>
  Object.assign(element.style, { left: `${left * 100}%`, top: `${top * 100}%`, width: `${(right - left) * 100}%`, height: `${(bottom - top) * 100}%` });
