import { useCallback, useEffect, useReducer, useRef, useState } from 'react';

import type { TurnResult } from '../api/client';
import { pcmWorkletUrl } from './pcmWorklet';
import { SILENCE, useSpeech } from './useSpeech';
import { initialVoiceState, voiceReducer, type ServerMessage } from './voiceState';

type Options = {
  /** The session to talk in; creates one when there is none yet. */
  ensureSession?: () => Promise<number>;
  /** Or a socket of its own, for dictation outside a session (e.g. /ws/projects/3/dictate). */
  socketPath?: string;
  onTurn?: (turn: TurnResult) => void;
  /** Dictation finished: the words, for the message box. */
  onDictation?: (text: string) => void;
};

const SPEAK_KEY = 'gnovel:speakReplies';

function socketUrl(path: string) {
  const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws';
  return `${scheme}://${window.location.host}${path}`;
}

export function useVoice({ ensureSession, socketPath, onTurn, onDictation }: Options) {
  const [state, dispatch] = useReducer(voiceReducer, initialVoiceState);
  const [handsFree, setHandsFreeState] = useState(false);
  const [speakReplies, setSpeakRepliesState] = useState(
    () => localStorage.getItem(SPEAK_KEY) === 'true',
  );
  const setSpeakReplies = useCallback((on: boolean) => {
    localStorage.setItem(SPEAK_KEY, String(on));
    setSpeakRepliesState(on);
  }, []);
  // Dictating into the message box (as opposed to a spoken turn).
  const [dictating, setDictatingState] = useState(false);
  const dictatingRef = useRef(false);
  const setDictating = (on: boolean) => {
    dictatingRef.current = on;
    setDictatingState(on);
  };

  const socket = useRef<WebSocket | null>(null);
  const context = useRef<AudioContext | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const {
    speech,
    play: playMessage,
    pause: pauseSpeech,
    resume: resumeSpeech,
    stop: stopSpeech,
  } = useSpeech(audio);
  const sending = useRef(false);
  const handsFreeRef = useRef(false);
  const speakRef = useRef(true);
  const onTurnRef = useRef(onTurn);
  onTurnRef.current = onTurn;
  const onDictationRef = useRef(onDictation);
  onDictationRef.current = onDictation;
  speakRef.current = speakReplies;

  const talk = useCallback(
    (mode: 'talk' | 'dictate' = 'talk') => {
      const ws = socket.current;
      if (!ws || ws.readyState !== WebSocket.OPEN) return;
      stopSpeech();
      dispatch({ type: 'status', status: 'starting' });
      ws.send(JSON.stringify({ type: 'start', hands_free: handsFreeRef.current, mode }));
      sending.current = true;
    },
    [stopSpeech],
  );

  const stopTalking = useCallback(() => {
    if (!sending.current) return;
    sending.current = false;
    socket.current?.send(JSON.stringify({ type: 'stop' }));
  }, []);

  const close = useCallback(() => {
    sending.current = false;
    dictatingRef.current = false;
    setDictatingState(false);
    socket.current?.close();
    socket.current = null;
    stream.current?.getTracks().forEach((track) => track.stop());
    stream.current = null;
    void context.current?.close();
    context.current = null;
    stopSpeech();
    dispatch({ type: 'status', status: 'off' });
  }, [stopSpeech]);

  const handleMessage = useCallback(
    async (message: ServerMessage) => {
      if (message.type === 'processing' || message.type === 'error') sending.current = false;
      dispatch({ type: 'server', message });
      if (dictatingRef.current && ['dictation', 'empty', 'error'].includes(message.type)) {
        if (message.type === 'dictation') onDictationRef.current?.(message.text);
        // Release the microphone until the next dictation.
        socket.current?.close();
        socket.current = null;
        stream.current?.getTracks().forEach((track) => track.stop());
        stream.current = null;
        void context.current?.close();
        context.current = null;
        setDictating(false);
        dispatch({ type: 'status', status: 'off' });
        return;
      }
      if (message.type === 'empty' && handsFreeRef.current) return talk();
      if (message.type !== 'turn') return;

      onTurnRef.current?.(message.turn);
      // Hands-free always answers aloud; otherwise only with "Read replies aloud".
      if ((speakRef.current || handsFreeRef.current) && audio.current) {
        dispatch({ type: 'status', status: 'speaking' });
        try {
          await playMessage(message.turn.assistant_message.id);
        } catch (error) {
          dispatch({ type: 'fail', error: `Could not play the reply: ${String(error)}` });
        }
        if (socket.current) dispatch({ type: 'status', status: 'ready' });
      }
      if (handsFreeRef.current && socket.current) talk();
    },
    [talk, playMessage],
  );

  /** Open the microphone and the socket. Call from a tap (browsers require a gesture). */
  const open = useCallback(
    async (then: 'talk' | 'dictate' | null = null) => {
      if (socket.current) return;
      dispatch({ type: 'status', status: 'connecting' });
      try {
        stopSpeech();
        audio.current ??= new Audio();
        audio.current.src = SILENCE;
        void audio.current.play().catch(() => undefined);

        let path = socketPath;
        if (!path) {
          if (!ensureSession) throw new Error('No voice session to talk in.');
          path = `/ws/sessions/${await ensureSession()}/voice`;
        }
        const media = await navigator.mediaDevices.getUserMedia({
          audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
        });
        stream.current = media;
        const ctx = new AudioContext();
        context.current = ctx;
        const workletUrl = pcmWorkletUrl();
        await ctx.audioWorklet.addModule(workletUrl);
        URL.revokeObjectURL(workletUrl);
        const node = new AudioWorkletNode(ctx, 'pcm-16k');
        node.port.onmessage = (event: MessageEvent<ArrayBuffer>) => {
          const ws = socket.current;
          if (sending.current && ws?.readyState === WebSocket.OPEN) ws.send(event.data);
        };
        ctx.createMediaStreamSource(media).connect(node);

        const ws = new WebSocket(socketUrl(path));
        ws.binaryType = 'arraybuffer';
        socket.current = ws;
        ws.onmessage = (event) => {
          if (typeof event.data === 'string') void handleMessage(JSON.parse(event.data));
        };
        ws.onclose = () => {
          if (socket.current === ws) {
            close();
            dispatch({ type: 'fail', error: 'Voice connection closed.' });
          }
        };
        await new Promise<void>((resolve, reject) => {
          ws.onopen = () => resolve();
          ws.onerror = () => reject(new Error('Could not connect to the voice server.'));
        });
        dispatch({ type: 'status', status: 'ready' });
        if (then === 'dictate') talk('dictate');
        else if (then === 'talk' || handsFreeRef.current) talk();
      } catch (error) {
        close();
        const message =
          error instanceof DOMException && error.name === 'NotAllowedError'
            ? 'Microphone permission was denied.'
            : String(error instanceof Error ? error.message : error);
        dispatch({ type: 'fail', error: message });
      }
    },
    [ensureSession, socketPath, handleMessage, close, talk, stopSpeech],
  );

  const setHandsFree = useCallback(
    (on: boolean) => {
      handsFreeRef.current = on;
      setHandsFreeState(on);
      if (on && state.status === 'ready') talk();
      if (!on) stopTalking();
    },
    [state.status, talk, stopTalking],
  );

  /** Start dictating into the message box (opens the microphone). Call from a tap. */
  const dictate = useCallback(() => {
    if (dictatingRef.current) return;
    setDictating(true);
    if (socket.current && state.status === 'ready') talk('dictate');
    else void open('dictate');
  }, [open, talk, state.status]);

  /** Unlock audio playback from a tap, so a reply can be read aloud when it arrives. */
  const primeAudio = useCallback(() => {
    audio.current ??= new Audio();
    audio.current.src = SILENCE;
    void audio.current.play().catch(() => undefined);
  }, []);

  /** Read any message aloud (the speaker button). */
  const speak = useCallback(
    async (messageId: number) => {
      try {
        await playMessage(messageId);
      } catch (error) {
        dispatch({ type: 'fail', error: `Could not play the message: ${String(error)}` });
      }
    },
    [playMessage],
  );

  useEffect(() => close, [close]);

  return {
    ...state,
    handsFree,
    speakReplies,
    dictating,
    dictate,
    primeAudio,
    open,
    close,
    talk,
    stopTalking,
    setHandsFree,
    setSpeakReplies,
    speak,
    speech,
    pauseSpeech,
    resumeSpeech,
    stopSpeech,
  };
}
