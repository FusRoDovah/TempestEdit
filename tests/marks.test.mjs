import assert from 'node:assert/strict';
import test from 'node:test';
import { between, Draft, drawing, endsOf, resized, simpler, spanned, wordAt } from '../tempestedit/ui/js/marks.js';

const words = [['One', 0.1, 0.1, 0.2, 0.12, 0], ['two', 0.25, 0.1, 0.35, 0.12, 0], ['three', 0.1, 0.2, 0.3, 0.22, 1], ['four', 0.4, 0.2, 0.5, 0.22, 1]];

test('finds the closest word', () => {
  assert.equal(wordAt(words, 0.26, 0.11), 1);
  assert.equal(wordAt(words, 0.9, 0.11), 1); // behind the end of the line
  assert.equal(wordAt(words, 0.12, 0.9), 2);
  assert.equal(wordAt([], 0, 0), -1);
});

test('marks from one word to another in both directions', () => {
  const boxes = [[0.25, 0.1, 0.35, 0.12], [0.1, 0.2, 0.3, 0.22]];
  assert.deepEqual(spanned(words, 1, 2), boxes);
  assert.deepEqual(spanned(words, 2, 1), boxes);
  assert.equal(spanned(words, 0, 3).length, 2);
});

test('lines keep their direction', () => {
  for (const points of [[[0.1, 0.8], [0.5, 0.2]], [[0.5, 0.2], [0.1, 0.8]], [[0.5, 0.2], [0.1, 0.2]], [[0.3, 0.9], [0.3, 0.1]]]) {
    endsOf(between(...points)).flat().forEach((value, index) => assert.ok(Math.abs(value - points.flat()[index]) < 1e-9));
  }
});

test('drawings fit into their box', () => {
  const { box, strokes } = drawing([[[0.2, 0.4], [0.6, 0.8]], [[0.4, 0.6]]]);
  assert.deepEqual(box, [0.2, 0.4, 0.6, 0.8]);
  assert.deepEqual(strokes[0], [[0, 0], [1, 1]]);
  assert.deepEqual(drawing([[[0.5, 0.5]]]).strokes, [[[0, 0]]]); // a dot
});

test('leaves out needless points', () => {
  const straight = Array.from({ length: 50 }, (_, index) => [index / 50, index / 50]);
  assert.equal(simpler(straight, 0.001).length, 2);
  assert.equal(simpler([[0, 0], [0.5, 1], [1, 0]], 0.001).length, 3);
  assert.equal(simpler([[0, 0], [1, 1], [0, 0]], 0.001).length, 3); // there and back
});

test('resizes at a corner', () => {
  assert.deepEqual(resized([0.2, 0.2, 0.4, 0.4], 'rb', [0.6, 0.5]), [0.2, 0.2, 0.6, 0.5]);
  const [left, top, right, bottom] = resized([0.2, 0.2, 0.4, 0.3], 'lt', [0, 0.15], 2);
  assert.deepEqual([right, bottom], [0.4, 0.3]);
  assert.ok(Math.abs((right - left) / (bottom - top) - 2) < 1e-9);
  assert.ok(resized([0.2, 0.2, 0.4, 0.4], 'rb', [0, 0])[2] > 0.2); // never turned inside out
});

test('undo and redo', () => {
  const draft = new Draft();
  draft.remember();
  draft.items.push({ text: '' });
  for (const text of ['a', 'ab', 'abc']) {
    draft.remember('0 text'); // typing counts as one change
    draft.items[0].text = text;
  }
  assert.ok(draft.undo());
  assert.equal(draft.items[0].text, '');
  assert.ok(draft.redo());
  assert.equal(draft.items[0].text, 'abc');
  draft.undo();
  draft.undo();
  assert.deepEqual(draft.items, []);
  assert.equal(draft.undo(), false);
  draft.remember();
  assert.equal(draft.redo(), false); // a new change ends the old future
});
