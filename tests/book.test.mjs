// Run with: node --test "tests/*.mjs"
import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';

globalThis.window = { pywebview: { api: {
  boot() {},
  pdf_pictures: async (path, first, count) => ({ ok: true, data: Array.from({ length: count }, (_, index) => `${path}${first + index}`) }),
} } };
const { Book } = await import('../tempestedit/ui/js/book.js');

let book;
const file = (name) => ({ path: name, name: `${name}.pdf`, size: 1, kind: 'pdf' });
const order = () => book.items.map((item) => (item.doc < 0 ? '_' : `${book.docs[item.doc].path}${item.index}`)).join(' ');
const select = (...places) => { book.selected = new Set(places.map((place) => book.items[place].id)); };

beforeEach(() => {
  book = new Book();
  book.add(file('a'), [[10, 20], [10, 20], [20, 10]]);
  book.add(file('b'), [[10, 20], [10, 20]]);
});

test('appends files', () => {
  assert.equal(order(), 'a0 a1 a2 b0 b1');
  assert.deepEqual(book.recipe(), { sources: ['a', 'b'], pages: [[0, 0, 0], [0, 1, 0], [0, 2, 0], [1, 0, 0], [1, 1, 0]] });
});

test('only used files are sources, numbered by their order', () => {
  select(3, 1); book.keep(); select(1); book.move(0);
  assert.equal(order(), 'b0 a1');
  assert.deepEqual(book.recipe(), { sources: ['b', 'a'], pages: [[0, 0, 0], [1, 1, 0]] });
});

test('turns pages and finds wide ones', () => {
  assert.equal(book.landscape.size, 1);
  book.turn(90, book.landscape);
  assert.equal(book.landscape.size, 0);
  select(0); book.turn(-90);
  assert.deepEqual(book.items.map((item) => item.turn), [270, 0, 90, 0, 0]);
  assert.equal(book.landscape.size, 1);
  book.undo(); book.undo();
  assert.deepEqual(book.items.map((item) => item.turn), [0, 0, 0, 0, 0]);
});

test('a blank page is as large as the page in front of it looks', () => {
  select(0); book.turn(90); book.blank();
  assert.equal(order(), 'a0 _ a1 a2 b0 b1');
  assert.deepEqual(book.recipe().pages[1], [-1, 20, 10]);
  book.turn(90);
  assert.deepEqual(book.recipe().pages[1], [-1, 10, 20]);
});

test('moves and removes whole files with their blank pages', () => {
  book.current = 1; book.blank();
  book.movePart(1, 0);
  assert.equal(order(), 'b0 b1 a0 a1 _ a2');
  book.movePart(0, 2);
  assert.equal(order(), 'a0 a1 _ a2 b0 b1');
  book.movePart(0, -1); book.movePart(1, 3);
  assert.equal(order(), 'a0 a1 _ a2 b0 b1');
  book.removePart(0);
  assert.equal(order(), 'b0 b1');
  assert.ok(book.has('b') && !book.has('a'));
  book.undo();
  assert.ok(book.has('a'));
});
