// AudioWorklet that turns microphone audio into 16 kHz mono 16-bit PCM, the format the
// backend streams to Deepgram. It posts ~100 ms ArrayBuffers to the main thread.
// Kept as a string and loaded from a Blob URL so it needs no separate build entry.
const source = `
class Pcm16kProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.step = sampleRate / 16000;
    this.pos = 0;
    this.buf = new Int16Array(1600);
    this.n = 0;
  }
  process(inputs) {
    const channel = inputs[0] && inputs[0][0];
    if (!channel) return true;
    while (this.pos < channel.length) {
      const v = Math.max(-1, Math.min(1, channel[Math.floor(this.pos)]));
      this.buf[this.n++] = v < 0 ? v * 0x8000 : v * 0x7fff;
      if (this.n === this.buf.length) {
        this.port.postMessage(this.buf.buffer.slice(0));
        this.n = 0;
      }
      this.pos += this.step;
    }
    this.pos -= channel.length;
    return true;
  }
}
registerProcessor('pcm-16k', Pcm16kProcessor);
`;

export function pcmWorkletUrl(): string {
  return URL.createObjectURL(new Blob([source], { type: 'application/javascript' }));
}
