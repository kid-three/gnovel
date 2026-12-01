import { describe, expect, it } from 'vitest';

import { initialVoiceState, voiceReducer, type VoiceState } from './voiceState';

const ready: VoiceState = { ...initialVoiceState, status: 'ready' };

describe('voiceReducer', () => {
  it('walks through one utterance', () => {
    let state = voiceReducer(ready, { type: 'status', status: 'starting' });
    state = voiceReducer(state, { type: 'server', message: { type: 'listening' } });
    expect(state.status).toBe('listening');
    state = voiceReducer(state, {
      type: 'server',
      message: { type: 'transcript', text: 'Hola Ximena', final: false },
    });
    expect(state.transcript).toBe('Hola Ximena');
    state = voiceReducer(state, {
      type: 'server',
      message: { type: 'processing', text: 'Hola Ximena pelea' },
    });
    expect(state).toMatchObject({ status: 'thinking', transcript: 'Hola Ximena pelea' });
  });

  it('reports silence and errors without closing voice mode', () => {
    const empty = voiceReducer(ready, { type: 'server', message: { type: 'empty' } });
    expect(empty).toMatchObject({ status: 'ready', error: "I didn't catch that." });
    const failed = voiceReducer(ready, {
      type: 'server',
      message: { type: 'error', message: 'Deepgram API key is not set' },
    });
    expect(failed).toMatchObject({ status: 'ready', error: 'Deepgram API key is not set' });
    // Starting again clears the old error.
    expect(voiceReducer(failed, { type: 'status', status: 'starting' }).error).toBeNull();
  });
});
