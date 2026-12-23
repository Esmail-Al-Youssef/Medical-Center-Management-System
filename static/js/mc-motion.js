/* Motion is ALWAYS on (product decision: no user switch, the OS "reduce motion" setting is not followed).
   Runs BLOCKING in <head> (before first paint) and sets on <html>: data-motion="on", data-motion-active="1".
   All motion here is calm (no flashing/shaking). `window.mcMotion` is kept as a tiny compatibility shim for older callers.
   Also turns the login "mc-from" flag into data-from="login" so the exit timing applies to the page after sign-in. */
(() => {
  'use strict';
  const root = document.documentElement;
  root.dataset.motion = 'on';
  root.dataset.motionActive = '1';
  window.mcMotion = { mode: 'on', active: () => true, set: () => {}, cycle: () => {} };
  try {
    if (window.sessionStorage.getItem('mc-from') === 'login') { root.dataset.from = 'login'; window.sessionStorage.removeItem('mc-from'); }
  } catch (e) { /* ignore */ }
})();
