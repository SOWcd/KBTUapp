type Clip = 'capture' | 'castle' | 'game-end' | 'game-start' | 'illegal' | 'move-check' |
  'move-opponent' | 'move-self' | 'premove' | 'promote';
type Sound = Clip | 'tick';

// Each entry is a sequence of wood strikes: offset, pitch and gain.
const cues: Record<Sound, readonly (readonly [number, number, number])[]> = {
  'capture': [[0, .83, 1], [.027, 1.45, .7]],
  'castle': [[0, .95, .85], [.052, 1.18, .8]],
  'game-end': [[0, 1.55, .85], [.082, 2.3, .6]],
  'game-start': [[0, 1.35, .75], [.058, 1.8, .8]],
  'illegal': [[0, .63, .7], [.042, .6, .55]],
  'move-check': [[0, 1.24, .9], [.035, 2.05, .65]],
  'move-opponent': [[0, .9, .8]],
  'move-self': [[0, 1, 1]],
  'premove': [[0, 1.8, .4]],
  'promote': [[0, 1.24, .65], [.032, 1.8, .7], [.064, 2.65, .7]],
  'tick': [[0, 3.4, .45]],
};
const decoded: Partial<Record<Sound, AudioBuffer>> = {};
const active = new Set<AudioBufferSourceNode>();
let context: AudioContext | undefined;
let enabled = true;
try { enabled = localStorage.getItem('kb.chessSound') !== 'off'; } catch { /* storage may be blocked */ }

function clip(audio: AudioContext, kind: Sound) {
  const strikes = cues[kind];
  const duration = strikes.at(-1)![0] + .06;
  const buffer = audio.createBuffer(1, Math.ceil(audio.sampleRate * duration), audio.sampleRate);
  const samples = buffer.getChannelData(0);
  for (const [offset, pitch, gain] of strikes) {
    const start = Math.round(offset * audio.sampleRate);
    for (let i = start; i < samples.length; i++) {
      const t = (i - start) / audio.sampleRate;
      const angle = t * 2 * Math.PI * pitch;
      const body = (.21 * Math.sin(angle * 212) + .12 * Math.sin(angle * 421) +
        .08 * Math.sin(angle * 743)) * Math.exp(-t * 113);
      const contact = (Math.random() * 2 - 1) * .32 * Math.exp(-t * 470);
      samples[i] += (body + contact) * Math.min(1, t * 1600) * gain;
    }
  }
  return buffer;
}

function playBuffer(audio: AudioContext, buffer: AudioBuffer) {
  if (!enabled || audio.state !== 'running') return;
  const source = audio.createBufferSource();
  source.buffer = buffer;
  source.connect(audio.destination);
  active.add(source);
  source.onended = () => { active.delete(source); source.disconnect(); };
  source.start();
}

function play(kind: Sound) {
  const audio = context;
  if (!enabled || !audio) return;
  playBuffer(audio, decoded[kind] ??= clip(audio, kind));
}

export const chessSound = {
  get enabled() { return enabled; },
  set enabled(on: boolean) {
    enabled = on;
    if (!on) {
      for (const source of active) source.stop();
      active.clear();
    }
    try { localStorage.setItem('kb.chessSound', on ? 'on' : 'off'); } catch { /* storage may be blocked */ }
  },
  unlock() {
    if (!enabled || typeof AudioContext !== 'function') return;
    try {
      context ??= new AudioContext();
      if (context.state !== 'running') void context.resume().catch(() => {});
    } catch { /* the app may have lost its audio session */ }
  },
  play,
  move(san: string, own: boolean) {
    if (san.includes('=')) play('promote');
    else if (san.startsWith('O-O')) play('castle');
    else if (san.endsWith('+') || san.endsWith('#')) play('move-check');
    else if (san.includes('x')) play('capture');
    else play(own ? 'move-self' : 'move-opponent');
  },
};
