// The shared Tempest theme, drawn with the web adapter of the tempest-themes package.
// Used only with Look = Tempest theme; Edit works the same without TempestHome.
// A theme with background art shows it in place of the slime ornaments (setting theme_art).

import { call, request } from './api.js';

let active = false;
let art = true;

/** Draw the theme's background art, or the ornaments when it has none or art is off. */
function showArt(svg) {
  const host = document.getElementById('motif');
  const on = active && art && !!svg && host.childElementCount > 0;
  host.hidden = !on;
  document.documentElement.dataset.art = on ? 'on' : 'off';
}

async function paint() {
  try {
    const current = await call('theme_current');
    if (!active) return; // switched off while loading
    const svg = art ? current.motif : null;
    const result = window.TempestTheme.apply(current.theme, { motifSvg: svg, motifHost: document.getElementById('motif') });
    if (result.problems.length) console.warn('Theme problems', result.problems);
    showArt(svg);
  } catch (problem) {
    console.warn(problem);
  }
}

/** Called with the settings at the start and whenever they change. */
export function tempestLook(settings) {
  const on = settings.look === 'tempest';
  document.documentElement.dataset.theme = on ? 'tempest' : 'classic';
  const artChanged = settings.theme_art !== art;
  art = settings.theme_art;
  if (on !== active) {
    active = on;
    if (on) paint();
    else { document.getElementById('motif').replaceChildren(); showArt(null); }
  } else if (on && artChanged) {
    paint();
  }
}

/** The themes to choose from and Edit's own choice, for the settings page. */
export const tempestThemes = () => request('tempest_themes');

export async function chooseTempestTheme(theme) {
  const state = await request('set_tempest_theme', theme || null);
  if (active) paint();
  return state;
}

// Python calls this when the shared theme settings changed, in Edit or in any other Tempest app.
window.tempestThemeChanged = () => { if (active) paint(); };
