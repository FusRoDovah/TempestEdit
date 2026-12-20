import assert from 'node:assert/strict';
import { test } from 'node:test';
import { hsl, tiles } from '../tempestedit/ui/js/picture.js';

test('equal parts', () => {
  const found = tiles({ mode: 'parts', columns: 3, rows: 2 }, 101, 50);
  assert.deepEqual(found, { across: [0, 34, 67, 101], down: [0, 25, 50], count: 6 });
  assert.equal(tiles({ mode: 'parts', columns: 500, rows: 1 }, 10, 10).count, 10);
});

test('fixed size', () => {
  assert.deepEqual(tiles({ mode: 'size', width: 50, height: 30 }, 101, 50), { across: [0, 50, 100, 101], down: [0, 30, 50], count: 6 });
  assert.deepEqual(tiles({ mode: 'size', width: 50, height: 50 }, 100, 50).across, [0, 50, 100]);
});

test('colours', () => {
  assert.equal(hsl(255, 0, 0), 'hsl(0, 100%, 50%)');
  assert.equal(hsl(51, 102, 204), 'hsl(220, 60%, 50%)');
  assert.equal(hsl(128, 128, 128), 'hsl(0, 0%, 50%)');
  assert.equal(hsl(255, 0, 1), 'hsl(0, 100%, 50%)');
});
