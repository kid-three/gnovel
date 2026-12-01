import { useRef } from 'react';

import type { useVoice } from '../voice/useVoice';
import { voiceSupported } from '../voice/voiceState';

type Voice = ReturnType<typeof useVoice>;

const HOLD_MS = 400; // Held longer than this: release sends (push-to-talk). Shorter: tap toggles.

const buttonLabel: Record<Voice['status'], string> = {
  off: 'Start voice',
  connecting: 'Connecting…',
  ready: 'Tap or hold to talk',
  starting: 'Opening…',
  listening: 'Listening… tap to send',
  thinking: 'Thinking…',
  speaking: 'Speaking… tap to talk',
};

export function VoicePanel({ voice }: { voice: Voice }) {
  const pressedAt = useRef(0);

  if (!voiceSupported())
    return (
      <p className="rounded-xl border border-amber-500/40 p-3 text-sm text-amber-300">
        Voice needs a secure (HTTPS) address and a browser with microphone access. Open the app
        through its Tailscale HTTPS address, or on this machine at localhost.
      </p>
    );

  const { status } = voice;
  const busy = status === 'connecting' || status === 'starting' || status === 'thinking';

  function onPointerDown() {
    pressedAt.current = Date.now();
    if (status === 'off') void voice.open();
    else if (status === 'ready' || status === 'speaking') voice.talk();
    else if (status === 'listening') voice.stopTalking();
  }

  function onPointerUp() {
    // Released after a long press while listening: push-to-talk, so send now.
    if (status === 'ready' || status === 'speaking' || status === 'starting') {
      if (Date.now() - pressedAt.current > HOLD_MS && !voice.handsFree) voice.stopTalking();
    }
  }

  return (
    <section aria-label="Voice" className="space-y-3">
      <button
        type="button"
        onPointerDown={onPointerDown}
        onPointerUp={onPointerUp}
        onContextMenu={(event) => event.preventDefault()}
        disabled={busy}
        aria-pressed={status === 'listening'}
        className={`mx-auto flex h-32 w-32 touch-none select-none items-center justify-center rounded-full p-4 text-center text-sm font-medium transition ${
          status === 'listening'
            ? 'scale-105 bg-red-500 text-white shadow-lg shadow-red-500/30'
            : 'bg-amber-500 text-zinc-900'
        } disabled:opacity-60`}
      >
        {buttonLabel[status]}
      </button>

      {voice.transcript && (
        <p className="text-center text-sm italic text-zinc-300" aria-live="polite">
          “{voice.transcript}”
        </p>
      )}
      {voice.error && <p className="text-center text-sm text-red-400">{voice.error}</p>}

      <div className="flex flex-wrap items-center justify-center gap-4 text-sm text-zinc-300">
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={voice.handsFree}
            onChange={(event) => voice.setHandsFree(event.target.checked)}
            className="accent-amber-400"
          />
          Hands-free
        </label>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={voice.speakReplies}
            onChange={(event) => voice.setSpeakReplies(event.target.checked)}
            className="accent-amber-400"
          />
          Read replies aloud
        </label>
        {status !== 'off' && (
          <button type="button" onClick={voice.close} className="text-zinc-400 underline">
            End voice
          </button>
        )}
      </div>
      <p className="text-center text-xs text-zinc-500">Speak English or Spanish, or mix them.</p>
    </section>
  );
}
