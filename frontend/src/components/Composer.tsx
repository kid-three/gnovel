import type { FormEvent, KeyboardEvent } from 'react';

import { appendText } from '../voice/appendText';
import type { useVoice } from '../voice/useVoice';
import { voiceSupported } from '../voice/voiceState';

type Voice = ReturnType<typeof useVoice>;

const handsFreeLabel: Record<Voice['status'], string> = {
  off: 'Starting…',
  connecting: 'Connecting…',
  ready: 'Ready',
  starting: 'Opening…',
  listening: 'Listening…',
  thinking: 'Thinking…',
  speaking: 'Speaking…',
};

/**
 * The message box: type, or tap the mic to dictate (it listens until you tap again, however
 * long you pause), edit, dictate more, and send when ready. Hands-free conversation is an
 * option below it.
 */
export function Composer({
  draft,
  setDraft,
  onSend,
  sending,
  voice,
  label = 'Message',
  placeholder,
  options = true,
}: {
  draft: string;
  setDraft: (text: string) => void;
  onSend: () => void;
  sending: boolean;
  voice: Voice;
  label?: string;
  placeholder?: string;
  /** Show "Read replies aloud" and "Hands-free conversation" below the box. */
  options?: boolean;
}) {
  const micAvailable = voiceSupported();
  const { status, dictating } = voice;
  const listening = dictating && status === 'listening';
  const transcribing = dictating && status === 'thinking';
  const opening = dictating && !listening && !transcribing;
  // While dictating, the words appear in the box as they are heard.
  const shown = dictating ? appendText(draft, voice.transcript) : draft;
  const canSend = !sending && !dictating && draft.trim().length > 0;

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (canSend) onSend();
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    // Enter sends on a keyboard; Shift+Enter makes a new line.
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  }

  if (voice.handsFree)
    return (
      <section
        aria-label="Hands-free conversation"
        className="space-y-2 rounded-2xl border border-amber-500/40 bg-zinc-900 p-3"
      >
        <div className="flex items-center gap-3">
          <Bars active={status === 'listening' || status === 'speaking'} />
          <p className="mr-auto text-sm font-medium" aria-live="polite">
            {handsFreeLabel[status]}
          </p>
          <button
            type="button"
            onClick={() => {
              voice.setHandsFree(false);
              voice.close();
            }}
            className="rounded-lg border border-zinc-700 px-3 py-2 text-sm"
          >
            End hands-free
          </button>
        </div>
        {voice.transcript && <p className="text-sm italic text-zinc-300">“{voice.transcript}”</p>}
        <p className="text-xs text-zinc-500">
          Talk; a pause of a second and a half sends it, and the reply is read aloud.
        </p>
        {voice.error && <p className="text-sm text-red-400">{voice.error}</p>}
      </section>
    );

  return (
    <div className="space-y-1.5">
      <form
        onSubmit={submit}
        className={`rounded-2xl border bg-zinc-800 p-2 ${
          listening ? 'border-red-500/70' : 'border-zinc-700 focus-within:border-amber-400'
        }`}
      >
        <textarea
          aria-label={label}
          value={shown}
          readOnly={dictating}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={onKeyDown}
          rows={Math.min(8, Math.max(2, shown.split('\n').length + Math.floor(shown.length / 60)))}
          placeholder={
            placeholder ??
            (micAvailable ? 'Type, or tap the mic and talk' : 'What are you thinking about?')
          }
          className="block w-full resize-none bg-transparent px-2 py-1 text-base placeholder:text-zinc-500 focus:outline-none"
        />
        <div className="flex items-center gap-2 pt-1">
          <p className="mr-auto pl-2 text-xs text-zinc-400" aria-live="polite">
            {listening
              ? 'Listening… tap ✓ when you are done'
              : transcribing
                ? 'Transcribing…'
                : opening
                  ? 'Opening the microphone…'
                  : ''}
          </p>
          {micAvailable &&
            (listening ? (
              <button
                type="button"
                onClick={voice.stopTalking}
                aria-label="Done dictating"
                className="flex h-10 items-center gap-2 rounded-full bg-red-500 px-4 text-sm font-medium text-white"
              >
                <Bars active light />
                <CheckIcon />
              </button>
            ) : (
              <button
                type="button"
                onClick={voice.dictate}
                disabled={dictating || sending}
                aria-label="Dictate"
                className="flex h-10 w-10 items-center justify-center rounded-full border border-zinc-600 text-zinc-200 disabled:opacity-40"
              >
                <MicIcon />
              </button>
            ))}
          <button
            type="submit"
            disabled={!canSend}
            aria-label="Send"
            className="flex h-10 w-10 items-center justify-center rounded-full bg-amber-500 text-zinc-900 disabled:opacity-30"
          >
            <SendIcon />
          </button>
        </div>
      </form>
      {voice.error && !voice.handsFree && <p className="text-sm text-red-400">{voice.error}</p>}
      {options && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 px-1 text-xs text-zinc-400">
          <label className="flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={voice.speakReplies}
              onChange={(event) => voice.setSpeakReplies(event.target.checked)}
              className="accent-amber-400"
            />
            Read replies aloud
          </label>
          {micAvailable && (
            <button
              type="button"
              disabled={dictating}
              onClick={() => {
                voice.setHandsFree(true);
                void voice.open('talk');
              }}
              className="underline disabled:opacity-40"
            >
              Hands-free conversation
            </button>
          )}
          {!micAvailable && (
            <span>Dictation needs the app&rsquo;s HTTPS address and microphone access.</span>
          )}
        </div>
      )}
    </div>
  );
}

/** Three bouncing bars while sound is going in or out. */
function Bars({ active, light = false }: { active: boolean; light?: boolean }) {
  return (
    <span aria-hidden className="flex h-4 items-end gap-0.5">
      {[0, 150, 300].map((delay) => (
        <span
          key={delay}
          className={`w-1 rounded-sm ${light ? 'bg-white' : 'bg-amber-500'} ${
            active ? 'h-full animate-bounce' : 'h-2'
          }`}
          style={{ animationDelay: `${delay}ms` }}
        />
      ))}
    </span>
  );
}

const icon = 'h-5 w-5';
const MicIcon = () => (
  <svg
    viewBox="0 0 24 24"
    aria-hidden
    className={icon}
    fill="none"
    stroke="currentColor"
    strokeWidth="1.8"
    strokeLinecap="round"
  >
    <rect x="9" y="3" width="6" height="11" rx="3" />
    <path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21" />
  </svg>
);
const SendIcon = () => (
  <svg
    viewBox="0 0 24 24"
    aria-hidden
    className={icon}
    fill="none"
    stroke="currentColor"
    strokeWidth="2.2"
    strokeLinecap="round"
    strokeLinejoin="round"
  >
    <path d="M12 19V5M6 11l6-6 6 6" />
  </svg>
);
const CheckIcon = () => (
  <svg
    viewBox="0 0 24 24"
    aria-hidden
    className={icon}
    fill="none"
    stroke="currentColor"
    strokeWidth="2.4"
    strokeLinecap="round"
    strokeLinejoin="round"
  >
    <path d="M5 12.5l4.5 4.5L19 7.5" />
  </svg>
);
