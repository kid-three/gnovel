import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { appendText } from '../voice/appendText';
import type { useVoice } from '../voice/useVoice';
import * as voiceState from '../voice/voiceState';
import { Composer } from './Composer';

type Voice = ReturnType<typeof useVoice>;

function fakeVoice(overrides: Partial<Voice> = {}): Voice {
  return {
    status: 'off',
    transcript: '',
    error: null,
    handsFree: false,
    speakReplies: false,
    dictating: false,
    dictate: vi.fn(),
    stopTalking: vi.fn(),
    setSpeakReplies: vi.fn(),
    setHandsFree: vi.fn(),
    open: vi.fn(),
    close: vi.fn(),
    ...overrides,
  } as unknown as Voice;
}

function renderComposer(voice: Voice, draft = 'Ximena llega') {
  const onSend = vi.fn();
  const setDraft = vi.fn();
  render(
    <Composer draft={draft} setDraft={setDraft} onSend={onSend} sending={false} voice={voice} />,
  );
  return { onSend, setDraft };
}

describe('Composer', () => {
  afterEach(() => vi.restoreAllMocks());

  it('appendText joins dictation to the draft with one space', () => {
    expect(appendText('', ' hola ')).toBe('hola');
    expect(appendText('Ximena', 'llega')).toBe('Ximena llega');
    expect(appendText('Ximena\n', 'llega')).toBe('Ximena\nllega');
    expect(appendText('Ximena', '  ')).toBe('Ximena');
  });

  it('the mic starts dictation; send sends the typed text', () => {
    vi.spyOn(voiceState, 'voiceSupported').mockReturnValue(true);
    const voice = fakeVoice();
    const { onSend } = renderComposer(voice);
    fireEvent.click(screen.getByRole('button', { name: 'Dictate' }));
    expect(voice.dictate).toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    expect(onSend).toHaveBeenCalled();
  });

  it('while dictating, shows the words in the box and holds Send until done', () => {
    vi.spyOn(voiceState, 'voiceSupported').mockReturnValue(true);
    const voice = fakeVoice({ dictating: true, status: 'listening', transcript: 'en el mercado' });
    const { onSend } = renderComposer(voice);
    const box = screen.getByLabelText('Message');
    expect(box).toHaveValue('Ximena llega en el mercado');
    expect(box).toHaveAttribute('readonly');
    expect(screen.getByText(/Listening… tap ✓ when you are done/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Done dictating' }));
    expect(voice.stopTalking).toHaveBeenCalled();
    expect(onSend).not.toHaveBeenCalled();
  });

  it('says it is transcribing after Done', () => {
    vi.spyOn(voiceState, 'voiceSupported').mockReturnValue(true);
    renderComposer(fakeVoice({ dictating: true, status: 'thinking' }));
    expect(screen.getByText('Transcribing…')).toBeInTheDocument();
  });

  it('hands-free replaces the box with a status bar and an end button', () => {
    vi.spyOn(voiceState, 'voiceSupported').mockReturnValue(true);
    const voice = fakeVoice({ handsFree: true, status: 'listening', transcript: 'una escena' });
    renderComposer(voice);
    expect(screen.queryByLabelText('Message')).not.toBeInTheDocument();
    expect(screen.getByText('Listening…')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'End hands-free' }));
    expect(voice.setHandsFree).toHaveBeenCalledWith(false);
    expect(voice.close).toHaveBeenCalled();
  });
});
