/**
 * Replaces audio playback in the page with a fake clock, so tests can see play, pause, progress
 * and end without real sound. Pass to page.addInitScript. Blob audio (a spoken part) lasts
 * `seconds`; anything else (the silent unlock clip) ends at once.
 *
 * window.__audioLog records, in order, each play() (with the element's number and whether the
 * page was inside a tap) and each fetch, to check the iPhone audio unlock.
 */
export function installFakeAudio(seconds: number) {
  const log: string[] = [];
  (window as unknown as { __audioLog: string[] }).__audioLog = log;
  const elements = new WeakMap<HTMLMediaElement, number>();
  let nextElement = 1;
  const originalFetch = window.fetch.bind(window);
  window.fetch = (input, init) => {
    const url = input instanceof Request ? input.url : String(input);
    log.push(`fetch ${new URL(url, location.href).pathname}`);
    return originalFetch(input, init);
  };

  type State = { paused: boolean; ended: boolean; time: number; timer: number };
  const states = new WeakMap<HTMLMediaElement, State>();
  const state = (el: HTMLMediaElement) => {
    let s = states.get(el);
    if (!s) states.set(el, (s = { paused: true, ended: false, time: 0, timer: 0 }));
    return s;
  };
  const duration = (el: HTMLMediaElement) => (el.src.startsWith('blob:') ? seconds : 0.05);
  const proto = HTMLMediaElement.prototype;
  const define = (name: string, get: (this: HTMLMediaElement) => unknown) =>
    Object.defineProperty(proto, name, { get, configurable: true });

  define('paused', function () {
    return state(this).paused;
  });
  define('ended', function () {
    return state(this).ended;
  });
  define('currentTime', function () {
    return state(this).time;
  });
  define('duration', function () {
    return duration(this);
  });

  const src = Object.getOwnPropertyDescriptor(proto, 'src')!;
  Object.defineProperty(proto, 'src', {
    configurable: true,
    get: src.get,
    set(value: string) {
      src.set!.call(this, value);
      const s = state(this);
      clearInterval(s.timer);
      Object.assign(s, { paused: true, ended: false, time: 0 });
    },
  });

  proto.play = function () {
    if (!elements.has(this)) elements.set(this, nextElement++);
    const kind = this.src.startsWith('blob:') ? 'speech' : 'unlock';
    const inTap = navigator.userActivation?.isActive ? 'in-tap' : 'no-tap';
    log.push(`play ${kind} element${elements.get(this)} ${inTap}`);
    const s = state(this);
    if (!s.paused) return Promise.resolve();
    if (s.ended) Object.assign(s, { ended: false, time: 0 });
    s.paused = false;
    this.dispatchEvent(new Event('play'));
    s.timer = window.setInterval(() => {
      s.time = Math.min(s.time + 0.1, duration(this));
      this.dispatchEvent(new Event('timeupdate'));
      if (s.time >= duration(this)) {
        clearInterval(s.timer);
        Object.assign(s, { paused: true, ended: true });
        this.dispatchEvent(new Event('pause'));
        this.dispatchEvent(new Event('ended'));
      }
    }, 100);
    return Promise.resolve();
  };

  proto.pause = function () {
    const s = state(this);
    if (s.paused) return;
    clearInterval(s.timer);
    s.paused = true;
    this.dispatchEvent(new Event('pause'));
  };
}
