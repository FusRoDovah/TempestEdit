import assert from 'node:assert/strict';
import test from 'node:test';
import { children, matching } from '../tempestedit/ui/js/tree.js';

const ENTRIES = [['b.txt', false, 5, '', false], ['a\\x\\1.txt', false, 10, '', true], ['a', true, 0, '', false], ['a\\2.txt', false, 20, '', false], ['empty', true, 0, '', false], ['ab\\c.txt', false, 1, '', false]];

test('folders are put together from paths', () => {
  const top = children(ENTRIES, '');
  assert.deepEqual(top.map((entry) => [entry.name, entry.folder, entry.files, entry.size]), [['a', true, 2, 30], ['ab', true, 1, 1], ['empty', true, 0, 0], ['b.txt', false, 1, 5]]);
  assert.equal(top[0].encrypted, true);
  assert.deepEqual(children(ENTRIES, 'a').map((entry) => entry.path), ['a\\x', 'a\\2.txt']);
  assert.deepEqual(children(ENTRIES, 'empty'), []);
});

test('search looks at the whole path', () => {
  assert.deepEqual(matching(ENTRIES, 'A TXT').map((entry) => entry.path), ['a\\x\\1.txt', 'a\\2.txt', 'ab\\c.txt']);
});
