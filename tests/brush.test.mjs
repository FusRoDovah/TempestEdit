import assert from 'node:assert/strict';
import test from 'node:test';
import { follow } from '../tempestedit/ui/js/picture.js';

test('strokes skip places that are almost the same', () => {
  const stroke = [0.1];
  assert.ok(follow(stroke, 0.5, 0.5));
  assert.ok(!follow(stroke, 0.501, 0.5));
  assert.ok(follow(stroke, 0.52, 0.5));
  assert.deepEqual(stroke, [0.1, 0.5, 0.5, 0.52, 0.5]);
});

test('strokes stay near the picture', () => {
  const stroke = [0.1];
  follow(stroke, 3, -2);
  assert.deepEqual(stroke, [0.1, 1.2, -0.2]);
});
