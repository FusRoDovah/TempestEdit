// Controls for effects that images and animations have in common (see operations/effects.py).

import { button, checkbox, h, labelled, select } from './dom.js';
import { colorField, FILTERS, number, slider, tabs } from './edits.js';
import { textAnd } from './panel.js';
import { request } from './api.js';
import { state } from './state.js';

const PRESETS = [['gotham', 'Gotham'], ['lomo', 'Lomo'], ['nashville', 'Nashville'], ['toaster', 'Toaster'],
  ['monochrome', 'Black or white only']];
const ARTS = [['none', 'None'], ['oil', 'Oil painting'], ['emboss', 'Emboss'], ['posterize', 'Posterize'], ['solarize', 'Solarize'],
  ['halftone', 'Halftone dots'], ['pixels', 'Pixelate'], ['pixelart', 'Pixel art']];
const ART_PALETTES = [['8', '8 best colours'], ['16', '16 best colours'], ['32', '32 best colours'], ['64', '64 best colours'],
  ['gameboy', 'Game Boy'], ['pocket', 'Game Boy Pocket'], ['pico8', 'PICO-8'], ['c64', 'Commodore 64'], ['cga', 'CGA'], ['ega', 'EGA'],
  ['sweetie', 'Sweetie 16'], ['neon', 'Neon'], ['sepia', 'Sepia'], ['bw', 'Black and white']];
const NOISES = [['none', 'None'], ['gaussian', 'Gaussian'], ['uniform', 'Uniform'], ['laplacian', 'Laplacian'], ['impulse', 'Salt and pepper'],
  ['poisson', 'Poisson'], ['multiplicative', 'Multiplicative']];
const KEYS = [['none', 'Keep background'], ['edges', 'One colour, from the edges inwards'], ['all', 'One colour, everywhere'],
  ['light', 'Everything bright'], ['dark', 'Everything dark']];
const SIDES = [['none', 'None'], ['bottom', 'Below'], ['top', 'Above'], ['left', 'Left'], ['right', 'Right']];
export const PLACES = [['top-left', 'Top left'], ['top-center', 'Top'], ['top-right', 'Top right'], ['middle-left', 'Left'], ['center', 'Centre'],
  ['middle-right', 'Right'], ['bottom-left', 'Bottom left'], ['bottom-center', 'Bottom'], ['bottom-right', 'Bottom right']];

/** A colour that can also be missing (an empty text). */
export const maybeColor = (text, options, key, set, start = '#ffffff') => h('div', { class: 'flex flex-col gap-gutter-xs' },
  checkbox(text, Boolean(options[key]), (on) => set(key, on ? start : '', true)),
  options[key] && colorField('Colour', options, key, set));

/** A font of Windows or a font file. */
export function fontField(options, key, set) {
  const own = /[\\/]/.test(options[key]);
  const choices = [['', 'Standard'], ...(own ? [[options[key], options[key].split(/[\\/]/).pop()]] : []), ...(state.fonts ?? []).map((name) => [name, name])];
  if (!state.fonts) {
    request('fonts').then((names) => { state.fonts ??= names ?? []; set(key, options[key], true); });
  }
  return h('div', { class: 'flex items-end gap-gutter-sm' },
    h('div', { class: 'flex-1 min-w-0' }, labelled('Font', select(choices, options[key], (value) => set(key, value)))),
    button('File…', async () => {
      const path = await request('choose_one', 'font');
      if (path) set(key, path, true);
    }));
}

/** Painting what must not be removed with the background. `brush` is the tool; changed(active) redraws the page. */
export function keeper(options, brush, changed) {
  const tool = {
    active: false,
    toggle(on = !tool.active) { tool.active = on; changed(false); },
    controls: () => brush().controls(),
    target: () => ({ strokes: options().key_keep, stay: true, set: (strokes) => { options().key_keep = strokes; changed(true); } }),
  };
  return tool;
}

const pair = (...children) => h('div', { class: 'grid grid-cols-2 gap-gutter-sm' }, ...children);

/** Rare options for the size: more room around the picture. */
export const CANVAS = ['canvas_width', 'canvas_height', 'canvas_place', 'canvas_color'];
export const canvas = (options, set) => [
  h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, 'A larger canvas puts free space around the picture.'),
  pair(number('Canvas width (px)', options, 'canvas_width', set, 'as it is'), number('Canvas height (px)', options, 'canvas_height', set, 'as it is')),
  labelled('Position of the picture', select(PLACES, options.canvas_place, (value) => set('canvas_place', value))),
  maybeColor('Fill the new space', options, 'canvas_color', set)];

/** Rare options for the colours. */
export const LIGHT = ['exposure', 'gamma', 'hue', 'lightness', 'tint', 'tint_color'];
export const light = (options, set) => [
  slider('Exposure', options, 'exposure', [-30, 30], set, ' / 10 stops'),
  slider('Gamma', options, 'gamma', [20, 300], set),
  slider('Hue', options, 'hue', [-180, 180], set, '°'),
  slider('Lightness', options, 'lightness', [0, 200], set),
  slider('Tint', options, 'tint', [0, 100], set),
  colorField('Tint colour', options, 'tint_color', set)];

/** The other topics of pictures and animations, see panel.js. `protect` paints what stays (see keeper()). */
export function effectTiles(options, set, protect) {
  const look = options.preset === 'none' ? options.filter : options.preset;
  const setLook = (value) => {
    const plain = FILTERS.some(([key]) => key === value);
    options.filter = plain ? value : 'none';
    set('preset', plain ? 'none' : value);
  };
  const byColour = ['edges', 'all'].includes(options.key);
  return {
    effects: { id: 'effects', icon: 'auto_fix_high', name: 'Effects', marks: ['filter', 'preset', 'art', 'vignette', 'noise', 'swirl', 'implode', 'wave'],
      keys: ['filter', 'preset', 'art', 'art_amount', 'art_palette', 'art_dither', 'vignette', 'noise', 'noise_amount', 'swirl', 'implode', 'wave', 'wave_length'],
      content: () => [[
        labelled('Filter', select([...FILTERS, ...PRESETS], look, setLook)),
        labelled('Art style', select(ARTS, options.art, (value) => set('art', value, true))),
        options.art !== 'none' && slider('Strength', options, 'art_amount', [1, 100], set),
        options.art === 'pixelart' && labelled('Colours', select(ART_PALETTES, options.art_palette, (value) => set('art_palette', value))),
        options.art === 'pixelart' && checkbox('Dithering', options.art_dither, (value) => set('art_dither', value)),
        slider('Dark corners', options, 'vignette', [0, 100], set)], [
        slider('Swirl', options, 'swirl', [-720, 720], set, '°'),
        slider('Pinch (+) or bulge (−)', options, 'implode', [-100, 100], set),
        slider('Waves', options, 'wave', [0, 100], set),
        slider('Wave length', options, 'wave_length', [2, 100], set),
        labelled('Noise', select(NOISES, options.noise, (value) => set('noise', value, true))),
        options.noise !== 'none' && slider('Noise strength', options, 'noise_amount', [1, 100], set)]] },

    background: { id: 'background', icon: 'wallpaper', name: 'Background', title: 'Remove Background', marks: ['key', 'opacity', 'trim_clear'],
      keys: ['key', 'key_color', 'key_fuzz', 'key_soft', 'key_shrink', 'key_feather', 'key_despill', 'key_keep', 'key_fill', 'opacity', 'trim_clear'],
      reset: () => { protect.active = false; },
      content: () => [[
        labelled('Remove', select(KEYS, options.key, (value) => set('key', value, true))),
        ...(options.key === 'none' ? [] : [
          byColour && maybeColor('Choose the colour (otherwise from the corners)', options, 'key_color', set),
          byColour && window.EyeDropper && button('Pick From Screen', async () => {
            try { set('key_color', (await new window.EyeDropper().open()).sRGBHex, true); } catch { /* stopped with Escape */ }
          }),
          slider('Tolerance', options, 'key_fuzz', [0, 100], set),
          maybeColor('Fill with a new colour', options, 'key_fill', set),
          button(protect.active ? 'Done Painting' : options.key_keep.length ? 'Change What Is Protected' : 'Paint What Has to Stay', () => protect.toggle()),
          ...(protect.active ? [h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, 'Paint over everything that must not become transparent, for example white parts in front of a white background.'), ...protect.controls()] : []),
        ])], [
        ...(options.key === 'none' ? [] : [
          slider('Soft transition', options, 'key_soft', [0, 50], set),
          slider('Shrink edge', options, 'key_shrink', [0, 10], set, ' px'),
          slider('Soften edge', options, 'key_feather', [0, 10], set, ' px'),
          byColour && checkbox('Remove colour cast (green screen)', options.key_despill, (value) => set('key_despill', value))]),
        slider('Opacity of the picture', options, 'opacity', [1, 100], set),
        checkbox('Cut off transparent edges', options.trim_clear, (value) => set('trim_clear', value))]] },

    frame: { id: 'frame', icon: 'crop_original', name: 'Frame', title: 'Frame & Caption', marks: ['border', 'corners', 'fuzzy', 'camera', 'polaroid', 'reflect', 'caption'],
      keys: ['border', 'border_color', 'corners', 'fuzzy', 'camera', 'polaroid', 'polaroid_angle', 'reflect', 'reflect_size', 'reflect_gap', 'reflect_opacity',
        'caption', 'caption_place', 'caption_align', 'caption_font', 'caption_size', 'caption_color', 'caption_back'],
      content: () => [[
        slider('Border', options, 'border', [0, 100], set, ' px'),
        colorField('Border colour', options, 'border_color', set),
        slider('Round corners', options, 'corners', [0, 50], set),
        ...textAnd('Caption in a box above or below', options.caption, (value) => set('caption', value),
          tabs([['top', 'Above'], ['bottom', 'Below']], options.caption_place, (key) => set('caption_place', key, true)),
          tabs([['left', 'Left'], ['center', 'Centred'], ['right', 'Right']], options.caption_align, (key) => set('caption_align', key, true)),
          fontField(options, 'caption_font', set),
          slider('Size', options, 'caption_size', [2, 30], set),
          colorField('Text colour', options, 'caption_color', set),
          colorField('Box colour', options, 'caption_back', set))], [
        slider('Soft edges', options, 'fuzzy', [0, 50], set),
        checkbox('Camera display', options.camera, (value) => set('camera', value)),
        checkbox('Polaroid', options.polaroid, (value) => set('polaroid', value, true)),
        options.polaroid && slider('Angle', options, 'polaroid_angle', [-90, 90], set, '°'),
        labelled('Reflection', select(SIDES, options.reflect, (value) => set('reflect', value, true))),
        ...(options.reflect === 'none' ? [] : [
          slider('Reflection size', options, 'reflect_size', [1, 100], set),
          slider('Gap', options, 'reflect_gap', [0, 100], set, ' px'),
          slider('Reflection strength', options, 'reflect_opacity', [1, 100], set)])]] },
  };
}
