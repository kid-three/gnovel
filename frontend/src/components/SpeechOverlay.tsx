import type { Speech } from '../voice/useSpeech';

type Props = {
  speech: Speech | null;
  onPause: () => void;
  onResume: () => void;
  onStop: () => void;
};

const LABELS: Record<Speech['phase'], string> = {
  loading: 'Preparing audio…',
  playing: 'Reading aloud',
  paused: 'Paused',
};

/** A small bar at the top of the screen while a message is read aloud: pause, resume, stop. */
export function SpeechOverlay({ speech, onPause, onResume, onStop }: Props) {
  if (!speech) return null;
  const { phase, progress } = speech;
  return (
    <div
      role="region"
      aria-label="Reading aloud"
      className="fixed inset-x-0 top-[calc(0.5rem+env(safe-area-inset-top))] z-30 mx-auto w-fit max-w-[92%]"
    >
      <div className="relative flex items-center gap-3 overflow-hidden rounded-full border border-zinc-700 bg-zinc-900/95 py-1.5 pl-4 pr-1.5 shadow-lg shadow-black/40 backdrop-blur">
        <SpeakingIcon phase={phase} />
        <span role="status" className="text-sm text-zinc-200">
          {LABELS[phase]}
        </span>
        <div className="flex items-center gap-1">
          {phase !== 'loading' && (
            <button
              type="button"
              onClick={phase === 'playing' ? onPause : onResume}
              aria-label={phase === 'playing' ? 'Pause' : 'Resume'}
              className="flex h-9 w-9 items-center justify-center rounded-full bg-zinc-800 text-zinc-100 hover:bg-zinc-700"
            >
              {phase === 'playing' ? <PauseGlyph /> : <PlayGlyph />}
            </button>
          )}
          <button
            type="button"
            onClick={onStop}
            aria-label="Stop"
            className="flex h-9 w-9 items-center justify-center rounded-full bg-zinc-800 text-zinc-100 hover:bg-zinc-700"
          >
            <StopGlyph />
          </button>
        </div>
        <div
          aria-hidden
          className={`absolute inset-x-0 bottom-0 h-0.5 ${phase === 'loading' ? 'animate-pulse bg-amber-500/40' : 'bg-zinc-800'}`}
        >
          {phase !== 'loading' && (
            <div className="h-full bg-amber-500" style={{ width: `${progress * 100}%` }} />
          )}
        </div>
      </div>
    </div>
  );
}

/** Three bars that bounce while playing, sit still when paused, pulse while loading. */
function SpeakingIcon({ phase }: { phase: Speech['phase'] }) {
  return (
    <span aria-hidden className="flex h-4 items-end gap-0.5">
      {[0, 150, 300].map((delay) => (
        <span
          key={delay}
          className={`w-1 rounded-sm bg-amber-500 ${
            phase === 'playing'
              ? 'h-full animate-bounce'
              : phase === 'loading'
                ? 'h-2 animate-pulse'
                : 'h-2'
          }`}
          style={{ animationDelay: `${delay}ms` }}
        />
      ))}
    </span>
  );
}

const glyph = 'h-3.5 w-3.5 fill-current';
const PauseGlyph = () => (
  <svg viewBox="0 0 16 16" className={glyph}>
    <rect x="3" y="2" width="3.5" height="12" rx="1" />
    <rect x="9.5" y="2" width="3.5" height="12" rx="1" />
  </svg>
);
const PlayGlyph = () => (
  <svg viewBox="0 0 16 16" className={glyph}>
    <path d="M4 2.5v11a.5.5 0 0 0 .77.42l8.5-5.5a.5.5 0 0 0 0-.84l-8.5-5.5A.5.5 0 0 0 4 2.5z" />
  </svg>
);
const StopGlyph = () => (
  <svg viewBox="0 0 16 16" className={glyph}>
    <rect x="3" y="3" width="10" height="10" rx="1.5" />
  </svg>
);
