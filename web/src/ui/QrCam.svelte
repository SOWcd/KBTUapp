<script lang="ts">
  // Our own QR camera (the door scanner's, the admin's award scanner: our scanner
  // everywhere, not Telegram's). Decoding: the phone's own BarcodeDetector where it has one (Android), else ZXing in
  // wasm (iPhone: WebKit has none), served from our origin. The same code staying in view counts once per 4 s.
  // `live` goes 'failed' when the camera is refused or missing: the parent then offers Telegram's popup.
  import { onMount } from 'svelte';

  let { onscan, paused = false, live = $bindable() }: { onscan: (text: string) => void; paused?: boolean; live?: 'off' | 'on' | 'failed' } = $props();
  live = 'mediaDevices' in navigator ? 'off' : 'failed';

  let video: HTMLVideoElement;
  type Detector = { detect(src: HTMLVideoElement): Promise<{ rawValue: string }[]> };
  async function detector(): Promise<Detector> {
    const N = (window as unknown as { BarcodeDetector?: { new (o: object): Detector; getSupportedFormats(): Promise<string[]> } }).BarcodeDetector;
    if (N && (await N.getSupportedFormats().catch((): string[] => [])).includes('qr_code')) return new N({ formats: ['qr_code'] });
    const [{ BarcodeDetector, prepareZXingModule }, { default: wasm }] = await Promise.all([import('barcode-detector/ponyfill'), import('zxing-wasm/reader/zxing_reader.wasm?url')]);
    prepareZXingModule({ overrides: { locateFile: (p: string, prefix: string) => (p.endsWith('.wasm') ? wasm : prefix + p) } });
    return new BarcodeDetector({ formats: ['qr_code'] });
  }

  let ro: ResizeObserver | null = null;
  function fit() {
    const box = video?.parentElement, vw = video?.videoWidth, vh = video?.videoHeight;
    if (!box || !vw || !vh) return;
    const k = Math.max(box.clientWidth / vw, box.clientHeight / vh);
    video.style.width = vw * k + 'px'; video.style.height = vh * k + 'px';
  }

  onMount(() => {
    if (live === 'failed') return;
    let gone = false, dead = false, stream: MediaStream | null = null, last = { v: '', at: 0 };
    const stop = () => { stream?.getTracks().forEach((x) => x.stop()); stream = null; };
    (async () => {
      try {
        // the stream is kept the moment it comes: if the decoder failed first (offline, a chunk gone after a deploy)
        // it is stopped then, not left running with the light on
        const um = navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment', width: { ideal: 1280 } }, audio: false })
          .then((st) => { stream = st; if (gone || dead) stop(); return st; });
        um.catch(() => {}); // refused after the decoder already failed: nothing to report twice
        const [d, st] = await Promise.all([detector(), um]);
        if (gone) return;
        video.srcObject = st;
        await video.play();
        // iPhone's WebKit ignores object-fit on a camera <video> (letterboxed): we size it to
        // cover the box ourselves, now and whenever the stream or the box changes size
        // and its first frames come in another size before the real one: shown once the size has held for 300 ms (1.5 s at most)
        let dims = '', held = 0;
        for (let i = 0; i < 30 && !gone && held < 300; i++) {
          await new Promise((r) => setTimeout(r, 50));
          const d = video.videoWidth + 'x' + video.videoHeight;
          held = video.videoWidth && d === dims ? held + 50 : 0; dims = d;
        }
        if (gone) return;
        fit();
        video.addEventListener('resize', fit);
        ro = new ResizeObserver(fit); ro.observe(video.parentElement!);
        live = 'on';
        while (!gone) {
          if (!paused && video.readyState >= 2) {
            const v = (await d.detect(video).catch(() => []))[0]?.rawValue;
            const now = performance.now(); // a clock set back mid-scan must not hold the same code longer
            if (v && !paused && !gone && !(v === last.v && now - last.at < 4000)) { last = { v, at: now }; onscan(v); }
          }
          await new Promise((r) => setTimeout(r, 120));
        }
      } catch { dead = true; stop(); if (!gone) live = 'failed'; }
    })();
    return () => { gone = true; stop(); ro?.disconnect(); };
  });
</script>

<video bind:this={video} class:on={live === 'on'} playsinline muted></video>

<style>
  /* fades in once playing: no frame of the stream's own size before it fills the square */
  video { position: absolute; left: 50%; top: 50%; translate: -50% -50%; width: 100%; height: 100%; object-fit: cover; display: block; opacity: 0; transition: opacity 0.25s ease; }
  video.on { opacity: 1; }
</style>
