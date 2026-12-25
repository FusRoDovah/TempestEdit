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

test('every tool and offer leads to a section and a part of it', () => {
  const kinds = [...Object.keys(OFFERS)];
  const parts = { convert: () => kinds, video: () => ['edit', 'video'], audio: () => ['edit', 'audio', 'video'],
    gif: () => ['video', ...source('pages/gif_options').match(/const SECTIONS = .*/)[0].matchAll(/\['(\w+)'/g).map((found) => found[1])] };
  for (const [title, section, part] of targets) {
    assert.ok(SECTIONS.some((entry) => entry.id === section), title);
    if (!part) continue;
    if (parts[section]) assert.ok(parts[section]().includes(part), `${title}: ${part}`);
    else assert.match(source(`pages/${section}`), new RegExp(`\\['${part}', '`), `${title}: ${part}`);
  }
});

test('every group of options exists', () => {
  const all = ['edits', 'effects', 'pages/image', 'pages/video', 'pages/audio'].map(source).join('\n');
  for (const [title, , , group] of targets) {
    for (const name of [group ?? ''].flat().filter(Boolean)) assert.match(all, new RegExp(`(group|moreGroup)\\('${name}'`), `${title}: ${name}`);
  }
});
