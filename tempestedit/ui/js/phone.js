// Only in the Android app (see mobile.py): the calls into Python, and what the phone asks the page.
// Runs before all modules.

window.pywebview = { api: new Proxy({}, {
  get: (_, name) => async (...args) => {
    try {
      const reply = await fetch(`api/${name}`, { method: 'POST', body: JSON.stringify(args) });
      return await reply.json();
    } catch {
      return { ok: false, error: 'TempestEdit has to be started again' };
    }
  },
}) };
