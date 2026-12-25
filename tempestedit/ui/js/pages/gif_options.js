// The options beside the GIF editor, by topic (see panel.js).

import { checkbox, h, labelled, select } from '../dom.js';
import { colorField, colourTile, cropTile, defaults, number, sizeTile, slider } from '../edits.js';
import { CANVAS, canvas, effectTiles, LIGHT, light, PLACES } from '../effects.js';
import { layerTiles } from '../overlay.js';
import { tilePanel } from '../panel.js';
import { state } from '../state.js';

const TRANSITIONS = [['fade', 'Crossfade'], ...['push', 'slide', 'wipe'].flatMap((kind) => ['left', 'right', 'up', 'down'].map((way) => [`${kind}-${way}`,
  `${{ push: 'Push', slide: 'Slide over', wipe: 'Wipe' }[kind]} ${way}`])), ['circle', 'Growing circle']];
const FORMATS = [['gif', 'GIF (works everywhere)'], ['webp', 'WebP (small, modern)'], ['apng', 'APNG (lossless)'],
  ['avif', 'AVIF (smallest, slower)'], ['mp4', 'MP4 video'], ['webm', 'WebM video'], ['mov', 'MOV video'],
  ['sticker', 'WhatsApp sticker (512 px, 500 KB)'], ['doorbell', 'Doorbell GIF (240 px, 1 MB)'],
  ['png-sheet', 'Sprite sheet as PNG'], ['webp-sheet', 'Sprite sheet as WebP'], ['jpg-sheet', 'Sprite sheet as JPG'],
  ['png-zip', 'All frames as PNG (ZIP)'], ['jpg-zip', 'All frames as JPG (ZIP)'], ['webp-zip', 'All frames as WebP (ZIP)'],
  ['avif-zip', 'All frames as AVIF (ZIP)'], ['gif-zip', 'All frames as GIF (ZIP)'], ['bmp-zip', 'All frames as BMP (ZIP)'],
  ['c-array', 'C array for small displays (.h)']];
const WITH_QUALITY = ['webp', 'avif', 'mp4', 'webm', 'mov', 'jpg-zip', 'webp-zip', 'avif-zip', 'webp-sheet', 'jpg-sheet'];
const WITH_LOOP = ['gif', 'webp', 'apng', 'doorbell'];
const DITHERS = [['floyd', 'Floyd-Steinberg (best quality)'], ['riemersma', 'Riemersma (no visible rows)'], ['none', 'None (smallest file)'], ['bayer2', 'Ordered 2 × 2'],
  ['bayer3', 'Ordered 3 × 3'], ['bayer4', 'Ordered 4 × 4'], ['bayer8', 'Ordered 8 × 8'], ['dots4', 'Halftone 4 × 4'],
  ['dots6', 'Halftone 6 × 6'], ['dots8', 'Halftone 8 × 8'], ['circle5', 'Circles 5 × 5'], ['circle6', 'Circles 6 × 6'],
  ['circle7', 'Circles 7 × 7'], ['checks', 'Checks']];
const MOTIONS = [['none', 'None'], ['flag', 'Waving flag'], ['zoom_in', 'Zoom in'], ['zoom_out', 'Zoom out'], ['pulse', 'Pulse'],
  ['bob', 'Bob up and down'], ['sway', 'Sway left and right'], ['shake', 'Shake'], ['left', 'Scroll left'], ['right', 'Scroll right'],
  ['up', 'Scroll up'], ['down', 'Scroll down'], ['spin', 'Turn clockwise'], ['spin_back', 'Turn counter-clockwise'],
  ['swing', 'Swing like a sign'], ['hue', 'Rainbow colours'], ['glow', 'Glow'], ['negative', 'Flash inverted'], ['white', 'Flash white'],
  ['black', 'Flash black'], ['squash', 'Squash and stretch'], ['swirl', 'Swirl'], ['bulge', 'Bulge'], ['pixelate', 'Pixelate'],
  ['glitch', 'Glitch']];
const WITHOUT_STRENGTH = ['spin', 'spin_back', 'left', 'right', 'up', 'down', 'hue', 'negative'];

const pair = (...children) => h('div', { class: 'grid grid-cols-2 gap-gutter-sm' }, ...children);
const hint = (text) => h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, text);

function save(options, set) {
  const { format } = options;
  const gif = ['gif', 'doorbell'].includes(format);
  const array = format === 'c-array';
  const mono = array && options.bitmap === 'mono';
  const sheet = format.endsWith('-sheet');
  const choose = (text, key, choices, redraw) => labelled(text, select(choices, options[key], (value) => set(key, value, redraw)));
  return [[
    labelled('Save as', select(FORMATS, format, (value) => set('format', value, true))),
    WITH_QUALITY.includes(format) && slider('Quality', options, 'quality', [10, 100], set),
    gif && slider('Colours', options, 'colors', [2, 255], set, ''),
    gif && options.palette === 'shared' && slider('Lossy compression', options, 'lossy', [0, 100], set),
    array && choose('Pixels', 'bitmap', [['mono', 'Black and white (1 bit)'], ['gray', '16 shades of grey (4 bit)'], ['color', 'Colour (RGB565)']], true),
    mono && choose('Order of the bits', 'bit_order', [['horizontal', 'Rows, first pixel in the high bit'],
      ['vertical', 'Columns of 8 (SSD1306)'], ['xbm', 'Rows, first pixel in the low bit (XBM)']]),
    mono && slider('Threshold', options, 'threshold', [0, 100], set),
    sheet && pair(number('Columns', options, 'sheet_columns', set), number('Gap (px)', options, 'sheet_gap', set)),
    sheet && hint('0 columns make the sheet about square.'),
    sheet && checkbox('Gap around the outside too', options.sheet_edge, (value) => set('sheet_edge', value)),
    WITH_LOOP.includes(format) && number('How often it plays (0 = forever)', options, 'loops', set)], [
    labelled('Frames', select([[1, 'Keep all'], [2, 'Every 2nd (smaller file)'], [3, 'Every 3rd'], [4, 'Every 4th'], [5, 'Every 5th'], [10, 'Every 10th']],
      options.every, (value) => set('every', Number(value)))),
    checkbox('Join equal frames', options.dedupe, (value) => set('dedupe', value, true)),
    options.dedupe && slider('How different they may be', options, 'dedupe_fuzz', [0, 30], set),
    (gif || array) && choose('Dithering', 'dither', DITHERS),
    gif && choose('Colour tables', 'palette', [['shared', 'One for all frames (smaller)'], ['frame', 'One for every frame (more colours)']], true),
    gif && checkbox('Store every frame completely', options.full, (value) => set('full', value)),
    gif && hint('Complete frames make the file larger, but help if a program or display shows the animation wrongly.'),
    !['mp4', 'mov', 'jpg-zip', 'bmp-zip', 'jpg-sheet', 'c-array'].includes(format)
      && checkbox('Fill transparent areas', options.solid, (value) => set('solid', value, true)),
    gif && !options.solid && hint('GIF only knows visible and invisible. Fill the background for soft edges and reflections.'),
    colorField('Background colour', options, 'background', set)]];
}

const speed = (options, set) => [[
  slider('Speed', options, 'speed', [10, 400], set),
  checkbox('Play backwards', options.reverse, (value) => set('reverse', value)),
  checkbox('Forwards, then backwards', options.boomerang, (value) => set('boomerang', value, true)),
  options.boomerang && checkbox('Show the first and last frame twice', options.boomerang_ends, (value) => set('boomerang_ends', value))], [
  number('Total length (ms)', options, 'total_ms', set),
  hint('A total length replaces the speed; 0 switches it off.'),
  number('Hold the last frame longer (ms)', options, 'hold', set),
  number('Repeat in the file', options, 'repeat', set)]];

const motion = (options, set, still) => [[
  labelled('Move the whole picture', select(MOTIONS, options.motion, (value) => set('motion', value, true))),
  ...(options.motion === 'none' ? [] : [
    !WITHOUT_STRENGTH.includes(options.motion) && slider('Strength', options, 'motion_amount', [1, 100], set),
    slider('Rounds', options, 'motion_rounds', [1, 20], set, ''),
    still && pair(number('Frames', options, 'motion_frames', set), number('Time per frame (ms)', options, 'motion_ms', set)),
    hint('The tab “Result” shows the movement.')]),
  pair(number('Fade in (ms)', options, 'fade_in', set), number('Fade out (ms)', options, 'fade_out', set))], [
  labelled('Transition from frame to frame', select(TRANSITIONS, options.transition, (value) => set('transition', value))),
  pair(number('Length (ms)', options, 'crossfade', set), number('Steps', options, 'crossfade_steps', set)),
  hint('A length of 0 means no transition.'),
  checkbox('Also from the last to the first frame', options.crossfade_loop, (value) => set('crossfade_loop', value))]];

const mixed = (options, set) => [
  labelled('Frames that are not like the first', select([['fit', 'Fit in'], ['fill', 'Fill and cut off'], ['stretch', 'Stretch'], ['original', 'Keep their size']],
    options.mixed, (value) => set('mixed', value))),
  labelled('Their position', select(PLACES, options.align, (value) => set('align', value))),
  checkbox('First frame as background', options.first_behind, (value) => set('first_behind', value))];

/** What the button for saving says. */
export const saveText = (options) => {
  const name = FORMATS.find(([key]) => key === options.format)[1].split(' (')[0];
  return /^(All|Sprite)/.test(name) ? 'Save' : `Save as ${name}`;
};

/** context: { options, set(key, value, redraw), crop, protect, still, layers, layersChanged(redraw), tile, show(tile) } */
export function optionPanel({ options, set, crop, protect, still, layers, layersChanged, tile, show }) {
  const { effects, background, frame } = effectTiles(options, set, protect);
  return tilePanel([
    { id: 'format', icon: 'transform', name: 'Format', content: () => save(options, set) },
    sizeTile(options, set, [...canvas(options, set), ...mixed(options, set)], [...CANVAS, 'mixed', 'align', 'first_behind']),
    cropTile(options, set, crop),
    { id: 'speed', icon: 'speed', name: 'Speed', keys: ['speed', 'reverse', 'boomerang', 'boomerang_ends', 'total_ms', 'hold', 'repeat'], content: () => speed(options, set) },
    { id: 'motion', icon: 'animated_images', name: 'Motion', title: 'Motion & Fades', marks: ['motion', 'fade_in', 'fade_out', 'crossfade'],
      keys: ['motion', 'motion_amount', 'motion_rounds', 'motion_frames', 'motion_ms', 'fade_in', 'fade_out', 'transition', 'crossfade', 'crossfade_steps', 'crossfade_loop'],
      content: () => motion(options, set, still) },
    colourTile(options, set, light(options, set), LIGHT), effects, background, frame, ...layerTiles(layers, layersChanged),
  ], { options, base: { ...state.defaults.animation, ...defaults() }, set, tile, show });
}
