/**
 * Stop the screen dimming until the returned function is called. Best effort: if
 * it's unsupported or refused (e.g. low battery), the screen just dims as usual.
 */
export function keepScreenAwake(): () => void {
  let lock: WakeLockSentinel | undefined;
  let stopped = false;

  // The browser drops the lock whenever the tab is hidden, so ask again on return
  async function request() {
    if (document.visibilityState !== "visible") return;
    try {
      lock = await navigator.wakeLock?.request("screen");
      if (stopped) await lock?.release();
    } catch {
      // Nothing to do
    }
  }

  request();
  document.addEventListener("visibilitychange", request);
  return () => {
    stopped = true;
    document.removeEventListener("visibilitychange", request);
    lock?.release().catch(() => {});
  };
}
