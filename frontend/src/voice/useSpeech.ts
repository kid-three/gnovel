import { useCallback, useEffect, useRef, useState, type MutableRefObject } from 'react';

import { api, unwrap } from '../api/client';

// A tiny silent MP3: playing it during a tap unlocks audio playback on iOS Safari.
export const SILENCE =
  'data:audio/mpeg;base64,SUQzBAAAAAAAI1RTU0UAAAAPAAADTGF2ZjU4Ljc2LjEwMAAAAAAAAAAAAAAA//tQxAADB8AhSmxhIIEVCSiJrDCQBTcu3UrAIwUdkRgQbFAZC1CQEwTJ9mjRvBA4UOLD8nKVOWfh+UlK3z/177OXrfOdKl7pyn3Xf//WreyTRUoAWgBgkOAGbZHBgG1OF6zM82DWbZaUmMBptgQhGjsyYqc9ae9XFz280948NMBWInljyzsNRFLPWdnZGWrddDsjK1unuSrVN9jJsK8KuQtQCtMBjCEtImISdNKJOopIpBFpNSMbIHCSRpRR5iakjTiyzLhchUUBwCgyKiweBv/7UsQbg8isVNoMPMjAAAA0gAAABEVFGmgqK////9bP/6XCykxBTUUzLjEwMKqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq';

/** What is being read aloud: fetching the audio, playing it, or paused. */
export type Speech = {
  messageId: number;
  phase: 'loading' | 'playing' | 'paused';
  /** 0..1 through the message; 0 while loading. */
  progress: number;
};

/** One reading: stop() aborts it; the user's pause holds across the gap between parts. */
type Run = { controller: AbortController; paused: boolean; ready: boolean };

async function fetchParts(messageId: number) {
  return unwrap(
    await api.GET('/api/messages/{message_id}/speech/parts', {
      params: { path: { message_id: messageId } },
    }),
  );
}

async function fetchPart(messageId: number, part: number): Promise<Blob> {
  return unwrap(
    await api.POST('/api/messages/{message_id}/speech', {
      params: { path: { message_id: messageId }, query: { part } },
      parseAs: 'blob',
    }),
  ) as unknown as Blob;
}

/**
 * Read messages aloud on one shared audio element, one at a time, with pause, resume and stop.
 * A message comes in parts with a short first one: playback starts as soon as that arrives,
 * and each next part is fetched while the current one plays.
 * `play` resolves when the message ends or is stopped; it rejects only on real failures.
 */
export function useSpeech(audio: MutableRefObject<HTMLAudioElement | null>) {
  const [speech, setSpeech] = useState<Speech | null>(null);
  const current = useRef<Run | null>(null);

  const stop = useCallback(() => {
    const run = current.current;
    current.current = null;
    run?.controller.abort();
    audio.current?.pause();
    setSpeech(null);
  }, [audio]);

  const play = useCallback(
    async (messageId: number) => {
      stop();
      const el = (audio.current ??= new Audio());
      const run: Run = { controller: new AbortController(), paused: false, ready: false };
      current.current = run;
      const isCurrent = () => current.current === run;
      const update = (change: Partial<Speech>) => {
        if (isCurrent()) setSpeech((s) => s && { ...s, ...change });
      };
      setSpeech({ messageId, phase: 'loading', progress: 0 });
      // Still inside the tap here: unlock playback for when the audio arrives (iOS Safari).
      el.src = SILENCE;
      void el.play()?.catch(() => undefined);

      /** Play the loaded part to its end (or until stopped); hold if the user paused. */
      const playLoaded = (done: number, size: number, total: number) =>
        new Promise<void>((resolve, reject) => {
          run.controller.signal.addEventListener('abort', () => resolve());
          el.onended = () => resolve();
          el.onplay = () => update({ phase: 'playing' });
          el.onpause = () => {
            if (el.ended || !isCurrent()) return;
            run.paused = true; // Also when paused from the phone's media controls.
            update({ phase: 'paused' });
          };
          el.ontimeupdate = () => {
            if (el.duration > 0)
              update({ progress: (done + (size * el.currentTime) / el.duration) / total });
          };
          run.ready = true;
          if (run.paused) update({ phase: 'paused' });
          else
            Promise.resolve(el.play()).then(() => {
              if (!run.paused) update({ phase: 'playing' });
            }, reject);
        });

      let url: string | null = null;
      try {
        const { characters } = await fetchParts(messageId);
        const total = characters.reduce((sum, n) => sum + n, 0) || 1;
        let done = 0;
        // Stopped while a part was fetched: the backend still finishes, so just drop it.
        let next = characters.length ? fetchPart(messageId, 0) : null;
        for (let i = 0; next; i++) {
          const blob = await next;
          next = i + 1 < characters.length ? fetchPart(messageId, i + 1) : null;
          next?.catch(() => undefined); // Reported when awaited, not as unhandled.
          if (!isCurrent()) return;
          if (url) URL.revokeObjectURL(url);
          url = URL.createObjectURL(blob);
          el.src = url;
          const size = characters[i] ?? 0;
          await playLoaded(done, size, total);
          run.ready = false;
          el.onended = el.onplay = el.onpause = el.ontimeupdate = null;
          if (!isCurrent()) return;
          done += size;
          if (next && !run.paused) update({ phase: 'loading' }); // Until the next part plays.
        }
      } catch (error) {
        if (run.controller.signal.aborted) return;
        throw error;
      } finally {
        el.onended = el.onplay = el.onpause = el.ontimeupdate = null;
        if (url) URL.revokeObjectURL(url);
        if (isCurrent()) {
          current.current = null;
          setSpeech(null);
        }
      }
    },
    [audio, stop],
  );

  const pause = useCallback(() => {
    const run = current.current;
    if (!run) return;
    run.paused = true;
    audio.current?.pause();
    setSpeech((s) => s && { ...s, phase: 'paused' });
  }, [audio]);

  const resume = useCallback(() => {
    const run = current.current;
    if (!run) return;
    run.paused = false;
    if (run.ready) void audio.current?.play();
    else setSpeech((s) => s && { ...s, phase: 'loading' }); // The next part plays on arrival.
  }, [audio]);

  useEffect(() => stop, [stop]);

  return { speech, play, pause, resume, stop };
}
