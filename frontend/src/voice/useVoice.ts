import { useCallback, useEffect, useReducer, useRef, useState } from 'react';

import type { TurnResult } from '../api/client';
import { pcmWorkletUrl } from './pcmWorklet';
import { SILENCE, useSpeech } from './useSpeech';
import { initialVoiceState, voiceReducer, type ServerMessage } from './voiceState';

type Options = {
  /** The session to talk in; creates one when there is none yet. */
  ensureSession: () => Promise<number>;
  onTurn: (turn: TurnResult) => void;
};

function socketUrl(sessionId: number) {
  const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws';
  return `${scheme}://${window.location.host}/ws/sessions/${sessionId}/voice`;
}

export function useVoice({ ensureSession, onTurn }: Options) {
  const [state, dispatch] = useReducer(voiceReducer, initialVoiceState);
  const [handsFree, setHandsFreeState] = useState(false);
  const [speakReplies, setSpeakReplies] = useState(true);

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
  speakRef.current = speakReplies;

  const talk = useCallback(() => {
    const ws = socket.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    stopSpeech();
    dispatch({ type: 'status', status: 'starting' });
    ws.send(JSON.stringify({ type: 'start', hands_free: handsFreeRef.current }));
    sending.current = true;
  }, [stopSpeech]);

  const stopTalking = useCallback(() => {
    if (!sending.current) return;
    sending.current = false;
    socket.current?.send(JSON.stringify({ type: 'stop' }));
  }, []);

  const close = useCallback(() => {
    sending.current = false;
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
      if (message.type === 'empty' && handsFreeRef.current) return talk();
      if (message.type !== 'turn') return;

      onTurnRef.current(message.turn);
      if (speakRef.current && audio.current) {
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
  const open = useCallback(async () => {
    if (socket.current) return;
    dispatch({ type: 'status', status: 'connecting' });
    try {
      stopSpeech();
      audio.current ??= new Audio();
      audio.current.src = SILENCE;
      void audio.current.play().catch(() => undefined);

      const sessionId = await ensureSession();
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

      const ws = new WebSocket(socketUrl(sessionId));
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
      if (handsFreeRef.current) talk();
    } catch (error) {
      close();
      const message =
        error instanceof DOMException && error.name === 'NotAllowedError'
          ? 'Microphone permission was denied.'
          : String(error instanceof Error ? error.message : error);
      dispatch({ type: 'fail', error: message });
    }
  }, [ensureSession, handleMessage, close, talk, stopSpeech]);

  const setHandsFree = useCallback(
    (on: boolean) => {
      handsFreeRef.current = on;
      setHandsFreeState(on);
      if (on && state.status === 'ready') talk();
      if (!on) stopTalking();
    },
    [state.status, talk, stopTalking],
  );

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
