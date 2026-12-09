import { useCallback, useEffect, useRef, useState, type MutableRefObject } from 'react';

import { api, unwrap } from '../api/client';

// A tiny silent MP3: playing it during a tap unlocks audio playback on iOS Safari.
export const SILENCE =
  'data:audio/mpeg;base64,SUQzBAAAAAAAI1RTU0UAAAAPAAADTGF2ZjU4Ljc2LjEwMAAAAAAAAAAAAAAA//tQxAADB8AhSmxhIIEVCSiJrDCQBTcu3UrAIwUdkRgQbFAZC1CQEwTJ9mjRvBA4UOLD8nKVOWfh+UlK3z/177OXrfOdKl7pyn3Xf//WreyTRUoAWgBgkOAGbZHBgG1OF6zM82DWbZaUmMBptgQhGjsyYqc9ae9XFz280948NMBWInljyzsNRFLPWdnZGWrddDsjK1unuSrVN9jJsK8KuQtQCtMBjCEtImISdNKJOopIpBFpNSMbIHCSRpRR5iakjTiyzLhchUUBwCgyKiweBv/7UsQbg8isVNoMPMjAAAA0gAAABEVFGmgqK////9bP/6XCykxBTUUzLjEwMKqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq';

/** What is being read aloud: fetching the audio, playing it, or paused. */
export type Speech = {
  messageId: number;
  phase: 'loading' | 'playing' | 'paused';
  /** 0..1 through the audio; 0 while loading. */
  progress: number;
};

async function fetchSpeech(messageId: number): Promise<Blob> {
  return unwrap(
    await api.POST('/api/messages/{message_id}/speech', {
      params: { path: { message_id: messageId } },
      parseAs: 'blob',
    }),
  ) as unknown as Blob;
}

/**
 * Read messages aloud on one shared audio element, one at a time, with pause, resume and stop.
 * `play` resolves when the message ends or is stopped; it rejects only on real failures.
 */
export function useSpeech(audio: MutableRefObject<HTMLAudioElement | null>) {
  const [speech, setSpeech] = useState<Speech | null>(null);
  const current = useRef<AbortController | null>(null);

  const stop = useCallback(() => {
    const controller = current.current;
    current.current = null;
    controller?.abort();
    audio.current?.pause();
    setSpeech(null);
  }, [audio]);

  const play = useCallback(
    async (messageId: number) => {
      stop();
      const el = (audio.current ??= new Audio());
      const controller = new AbortController();
      current.current = controller;
      const isCurrent = () => current.current === controller;
      setSpeech({ messageId, phase: 'loading', progress: 0 });
      // Still inside the tap here: unlock playback for when the audio arrives (iOS Safari).
      el.src = SILENCE;
      void el.play()?.catch(() => undefined);

      let url: string | null = null;
      try {
        // Stopped while it was fetched: the backend still finishes, so just drop the audio.
        const blob = await fetchSpeech(messageId);
        if (!isCurrent()) return;
        url = URL.createObjectURL(blob);
        el.src = url;
        await new Promise<void>((resolve, reject) => {
          controller.signal.addEventListener('abort', () => resolve());
          el.onended = () => resolve();
          el.onplay = () => {
            if (isCurrent()) setSpeech((s) => s && { ...s, phase: 'playing' });
          };
          el.onpause = () => {
            if (isCurrent() && !el.ended) setSpeech((s) => s && { ...s, phase: 'paused' });
          };
          el.ontimeupdate = () => {
            if (isCurrent() && el.duration > 0)
              setSpeech((s) => s && { ...s, progress: el.currentTime / el.duration });
          };
          Promise.resolve(el.play()).then(() => {
            if (isCurrent()) setSpeech((s) => s && { ...s, phase: 'playing' });
          }, reject);
        });
      } catch (error) {
        if (controller.signal.aborted) return;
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
    if (current.current) audio.current?.pause();
  }, [audio]);

  const resume = useCallback(() => {
    if (current.current) void audio.current?.play();
  }, [audio]);

  useEffect(() => stop, [stop]);

  return { speech, play, pause, resume, stop };
}
