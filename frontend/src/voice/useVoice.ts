import { useCallback, useEffect, useReducer, useRef, useState } from 'react';

import { api, unwrap, type TurnResult } from '../api/client';
import { pcmWorkletUrl } from './pcmWorklet';
import { initialVoiceState, voiceReducer, type ServerMessage } from './voiceState';

// A tiny silent MP3: playing it during a tap unlocks audio playback on iOS Safari.
const SILENCE =
  'data:audio/mpeg;base64,SUQzBAAAAAAAI1RTU0UAAAAPAAADTGF2ZjU4Ljc2LjEwMAAAAAAAAAAAAAAA//tQxAADB8AhSmxhIIEVCSiJrDCQBTcu3UrAIwUdkRgQbFAZC1CQEwTJ9mjRvBA4UOLD8nKVOWfh+UlK3z/177OXrfOdKl7pyn3Xf//WreyTRUoAWgBgkOAGbZHBgG1OF6zM82DWbZaUmMBptgQhGjsyYqc9ae9XFz280948NMBWInljyzsNRFLPWdnZGWrddDsjK1unuSrVN9jJsK8KuQtQCtMBjCEtImISdNKJOopIpBFpNSMbIHCSRpRR5iakjTiyzLhchUUBwCgyKiweBv/7UsQbg8isVNoMPMjAAAA0gAAABEVFGmgqK////9bP/6XCykxBTUUzLjEwMKqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq';

type Options = {
  /** The session to talk in; creates one when there is none yet. */
  ensureSession: () => Promise<number>;
  onTurn: (turn: TurnResult) => void;
};

function socketUrl(sessionId: number) {
  const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws';
  return `${scheme}://${window.location.host}/ws/sessions/${sessionId}/voice`;
}

/** Fetch a message read aloud (MP3) and play it on the given element. */
export async function playMessage(audio: HTMLAudioElement, messageId: number) {
  const blob = unwrap(
    await api.POST('/api/messages/{message_id}/speech', {
      params: { path: { message_id: messageId } },
      parseAs: 'blob',
    }),
  ) as unknown as Blob;
  const url = URL.createObjectURL(blob);
  audio.src = url;
  try {
    await audio.play();
    await new Promise<void>((resolve) => {
      audio.onended = () => resolve();
      audio.onpause = () => resolve();
    });
  } finally {
    URL.revokeObjectURL(url);
  }
}

export function useVoice({ ensureSession, onTurn }: Options) {
  const [state, dispatch] = useReducer(voiceReducer, initialVoiceState);
  const [handsFree, setHandsFreeState] = useState(false);
  const [speakReplies, setSpeakReplies] = useState(true);

  const socket = useRef<WebSocket | null>(null);
  const context = useRef<AudioContext | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const sending = useRef(false);
  const handsFreeRef = useRef(false);
  const speakRef = useRef(true);
  const onTurnRef = useRef(onTurn);
  onTurnRef.current = onTurn;
  speakRef.current = speakReplies;

  const talk = useCallback(() => {
    const ws = socket.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    audio.current?.pause();
    dispatch({ type: 'status', status: 'starting' });
    ws.send(JSON.stringify({ type: 'start', hands_free: handsFreeRef.current }));
    sending.current = true;
  }, []);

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
    audio.current?.pause();
    dispatch({ type: 'status', status: 'off' });
  }, []);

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
          await playMessage(audio.current, message.turn.assistant_message.id);
        } catch (error) {
          dispatch({ type: 'fail', error: `Could not play the reply: ${String(error)}` });
        }
        if (socket.current) dispatch({ type: 'status', status: 'ready' });
      }
      if (handsFreeRef.current && socket.current) talk();
    },
    [talk],
  );

  /** Open the microphone and the socket. Call from a tap (browsers require a gesture). */
  const open = useCallback(async () => {
    if (socket.current) return;
    dispatch({ type: 'status', status: 'connecting' });
    try {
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
  }, [ensureSession, handleMessage, close, talk]);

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
  const speak = useCallback(async (messageId: number) => {
    audio.current ??= new Audio();
    try {
      await playMessage(audio.current, messageId);
    } catch (error) {
      dispatch({ type: 'fail', error: `Could not play the message: ${String(error)}` });
    }
  }, []);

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
  };
}
