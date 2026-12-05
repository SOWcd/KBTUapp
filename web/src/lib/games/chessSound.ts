type Sound = 'move' | 'capture' | 'end' | 'tick';

let context: AudioContext | undefined;
let enabled = true;
try { enabled = localStorage.getItem('kb.chessSound') !== 'off'; } catch { /* storage may be blocked */ }

// A wood strike has a noisy contact followed by a short, inharmonic resonance.
function strike(t: number, noise: number, scale = 1): number {
  if (t < 0) return 0;
  const contact = noise * Math.exp(-t * 470) * .32;
  const body = (.21 * Math.sin(t * 2 * Math.PI * 212 * scale) +
    .12 * Math.sin(t * 2 * Math.PI * 421 * scale) +
    .08 * Math.sin(t * 2 * Math.PI * 743 * scale)) * Math.exp(-t * 113);
  return (contact + body) * Math.min(1, t * 1600);
}

function clip(audio: AudioContext, kind: Sound): AudioBuffer {
  const length = kind === 'end' ? .28 : kind === 'capture' ? .105 : kind === 'tick' ? .04 : .064;
  const buffer = audio.createBuffer(1, Math.ceil(audio.sampleRate * length), audio.sampleRate);
  const samples = buffer.getChannelData(0);
  for (let i = 0; i < samples.length; i++) {
    const t = i / audio.sampleRate;
    const noise = Math.random() * 2 - 1;
    if (kind === 'end') {
      samples[i] = strike(t, noise, 1.55) * .85 + strike(t - .082, noise, 2.3) * .6;
    } else if (kind === 'capture') {
      samples[i] = strike(t, noise, .83) + strike(t - .027, noise, 1.45) * .7;
    } else if (kind === 'tick') { // a clock's dry click: higher and quieter than a piece
      samples[i] = strike(t, noise * .3, 3.4) * .45;
    } else {
      samples[i] = strike(t, noise);
    }
  }
  return buffer;
}

const sounds: Partial<Record<Sound, AudioBuffer>> = {};

export const chessSound = {
  get enabled() { return enabled; },
  set enabled(on: boolean) {
    enabled = on;
    try { localStorage.setItem('kb.chessSound', on ? 'on' : 'off'); } catch { /* storage may be blocked */ }
  },
  unlock() {
    if (!enabled || typeof AudioContext !== 'function') return;
    try {
      context ??= new AudioContext();
      if (context.state !== 'running') void context.resume().catch(() => {});
    } catch { /* the app may have lost its audio session */ }
  },
  play(kind: Sound) {
    const audio = context;
    if (!enabled || !audio || audio.state !== 'running') return;
    const source = audio.createBufferSource();
    source.buffer = sounds[kind] ??= clip(audio, kind);
    source.connect(audio.destination);
    source.start();
  },
};
