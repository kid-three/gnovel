import type { TurnResult } from '../api/client';

export type VoiceStatus =
  | 'off' // voice mode closed
  | 'connecting' // opening the socket or the microphone
  | 'ready' // waiting for the author to talk
  | 'starting' // asked the backend to open a Deepgram stream
  | 'listening' // streaming audio
  | 'thinking' // utterance closed, waiting for the reply
  | 'speaking'; // playing the reply aloud

export type VoiceState = {
  status: VoiceStatus;
  transcript: string;
  error: string | null;
};

export type ServerMessage =
  | { type: 'listening' }
  | { type: 'transcript'; text: string; final: boolean }
  | { type: 'processing'; text: string }
  | { type: 'turn'; turn: TurnResult }
  | { type: 'dictation'; text: string; language: string }
  | { type: 'empty' }
  | { type: 'error'; message: string };

export type VoiceAction =
  | { type: 'server'; message: ServerMessage }
  | { type: 'status'; status: VoiceStatus }
  | { type: 'fail'; error: string };

export const initialVoiceState: VoiceState = { status: 'off', transcript: '', error: null };

export function voiceReducer(state: VoiceState, action: VoiceAction): VoiceState {
  switch (action.type) {
    case 'status':
      return {
        ...state,
        status: action.status,
        error: action.status === 'starting' ? null : state.error,
        transcript: action.status === 'starting' ? '' : state.transcript,
      };
    case 'fail':
      return { ...state, status: state.status === 'off' ? 'off' : 'ready', error: action.error };
    case 'server': {
      const message = action.message;
      switch (message.type) {
        case 'listening':
          return { ...state, status: 'listening' };
        case 'transcript':
          return { ...state, transcript: message.text };
        case 'processing':
          return { ...state, status: 'thinking', transcript: message.text || state.transcript };
        case 'turn':
        case 'dictation':
          return { ...state, status: 'ready', transcript: '' };
        case 'empty':
          return { ...state, status: 'ready', transcript: '', error: "I didn't catch that." };
        case 'error':
          return { ...state, status: 'ready', error: message.message };
      }
    }
  }
  return state;
}

/** Microphone capture needs a secure context (HTTPS or localhost) and Web Audio. */
export function voiceSupported(): boolean {
  return (
    typeof window !== 'undefined' &&
    window.isSecureContext &&
    !!navigator.mediaDevices?.getUserMedia &&
    typeof AudioWorkletNode !== 'undefined'
  );
}
