// The shared Tempest theme, drawn with the web adapter of the tempest-themes package.
// Used only with Look = Tempest theme; Edit works the same without TempestHome.

import { call, request } from './api.js';

let active = false;

async function paint() {
  try {
    const current = await call('theme_current');
    if (!active) return; // switched off while loading
    const result = window.TempestTheme.apply(current.theme);
    if (result.problems.length) console.warn('Theme problems', result.problems);
  } catch (problem) {
    console.warn(problem);
  }
}

/** Called with the settings at the start and whenever they change. */
export function tempestLook(settings) {
  const on = settings.look === 'tempest';
  document.documentElement.dataset.theme = on ? 'tempest' : 'classic';
  if (on !== active) {
    active = on;
    if (on) paint();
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
