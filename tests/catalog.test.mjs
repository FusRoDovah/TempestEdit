// The start page only offers what exists.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { OFFERS, POPULAR, SECTIONS } from '../tempestedit/ui/js/catalog.js';

const source = (name) => readFileSync(new URL(`../tempestedit/ui/js/${name}.js`, import.meta.url), 'utf8');
const tools = SECTIONS.flatMap((section) => (section.tools ?? []).map((tool) => [section.id, ...tool]));
const targets = [...tools.map(([section, title, , , part, group]) => [title, section, part, group]),
  ...Object.values(OFFERS).flatMap(([, , actions]) => actions.map(([title, , section, part, group]) => [title, section, part, group]))];

test('popular tools exist once', () => {
  for (const title of POPULAR) assert.equal(tools.filter((tool) => tool[1] === title).length, 1, title);
});

/** The topics of options that a page has, with those from the shared files. */
const topics = (...names) => names.flatMap((name) => [...source(name).matchAll(/\bid: '(\w+)', icon: '/g)].map((found) => found[1]));
const shared = ['edits', 'effects', 'overlay'];
const TOPICS = { image: topics('pages/image', ...shared), gif: topics('pages/gif_options', ...shared),
  video: topics('pages/video', 'edits'), audio: topics('pages/audio') };

test('every tool and offer leads to a section and a part of it', () => {
  const kinds = [...Object.keys(OFFERS)];
  const parts = { convert: kinds, video: ['edit', 'video'], audio: ['edit', 'audio', 'video'], gif: ['video', ...TOPICS.gif] };
  for (const [title, section, part] of targets) {
    assert.ok(SECTIONS.some((entry) => entry.id === section), title);
    if (!part) continue;
    if (parts[section]) assert.ok(parts[section].includes(part), `${title}: ${part}`);
    else assert.match(source(`pages/${section}`), new RegExp(`\\['${part}', '`), `${title}: ${part}`);
  }
});

test('every topic of options exists', () => {
  for (const [title, section, , topic] of targets) {
    if (topic) assert.ok(TOPICS[section]?.includes(topic), `${title}: ${topic}`);
  }
});

test('a topic exists once', () => {
  assert.equal(new Set(TOPICS.image).size, TOPICS.image.length);
  assert.ok(TOPICS.image.length >= 8 && TOPICS.gif.length >= 10);
});
