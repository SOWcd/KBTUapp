<script lang="ts">
  // A game's object for its cover in the picker (Games.svelte): one lit thing on a black stage, white light only, the
  // same in both themes (a cover is a picture, not a surface). Spy: one among the players, under a hat; Mafia: the moon
  // over the sleeping city, one window awake; Alias: a word that can't be said, and someone guessing; Chess: a knight on
  // its board. Each has one small life inside it (a glint, a window, the dots), never around it; it stops under another
  // sheet and for reduced motion. No filters: the life repaints the drawing, and a blur there would cost every frame.
  let { id }: { id: 'spy' | 'mafia' | 'alias' | 'chess' } = $props();
</script>

{#if id === 'spy'}
  <svg aria-hidden="true" viewBox="0 0 200 200" fill="none">
    <defs>
      <radialGradient id="ga-s-glass" cx=".34" cy=".28" r=".8"><stop stop-color="white" stop-opacity=".5"/><stop offset=".5" stop-color="white" stop-opacity=".07"/><stop offset="1" stop-color="white" stop-opacity=".3"/></radialGradient>
      <radialGradient id="ga-s-head" cx=".3" cy=".3" r=".85"><stop stop-color="rgb(150,150,158)"/><stop offset=".32" stop-color="rgb(48,48,54)"/><stop offset=".8" stop-color="rgb(10,10,12)"/><stop offset="1" stop-color="rgb(44,44,50)"/></radialGradient>
      <linearGradient id="ga-s-rim" x1="0" y1="0" x2="1" y2="1"><stop stop-color="white" stop-opacity=".95"/><stop offset=".5" stop-color="white" stop-opacity=".12"/><stop offset="1" stop-color="white" stop-opacity=".45"/></linearGradient>
      <linearGradient id="ga-s-hat" x1=".1" y1="0" x2=".9" y2="1"><stop stop-color="white"/><stop offset=".55" stop-color="rgb(206,206,214)"/><stop offset="1" stop-color="rgb(120,120,130)"/></linearGradient>
      <linearGradient id="ga-s-brim" x1="0" y1="0" x2="1" y2="0"><stop stop-color="white"/><stop offset=".6" stop-color="rgb(214,214,222)"/><stop offset="1" stop-color="rgb(128,128,138)"/></linearGradient>
      <radialGradient id="ga-s-floor" cx=".5" cy=".5" r=".5"><stop stop-color="white" stop-opacity=".2"/><stop offset="1" stop-color="white" stop-opacity="0"/></radialGradient>
      <clipPath id="ga-s-clip"><path d="M71 75c1-17 6-30 15-33 6-2 9 3 14 3s8-5 14-3c9 3 14 16 15 33-18 6-40 6-58 0z"/></clipPath>
    </defs>
    <!-- the players: glass, further and dimmer -->
    <g stroke="url(#ga-s-rim)" stroke-width="1" fill="url(#ga-s-glass)">
      <g opacity=".3"><circle cx="50" cy="60" r="13"/><circle cx="100" cy="30" r="12"/><circle cx="152" cy="62" r="13"/></g>
      <g opacity=".55"><circle cx="24" cy="112" r="18"/><circle cx="177" cy="114" r="18"/></g>
    </g>
    <ellipse cx="100" cy="184" rx="62" ry="9" fill="url(#ga-s-floor)"/>
    <!-- the one who is not what he seems -->
    <circle cx="100" cy="130" r="50" fill="url(#ga-s-head)"/>
    <circle cx="100" cy="130" r="49.4" stroke="url(#ga-s-rim)" stroke-width="1.2"/>
    <g transform="rotate(-9 100 86)">
      <ellipse cx="100" cy="92" rx="64" ry="12" fill="black" opacity=".6"/>
      <ellipse cx="100" cy="85" rx="64" ry="12" fill="url(#ga-s-brim)"/>
      <path d="M71 83c0-20 5-37 15-41 6-2 9 3 14 3s8-5 14-3c10 4 15 21 15 41-18 6.500-40 6.500-58 0z" fill="url(#ga-s-hat)"/>
      <path d="M71.300 75c18 6 39.400 6 57.400 0l.3 8c-18 6.500-40 6.500-58 0z" fill="rgb(16,16,18)"/>
      <path d="M100 45c-2 6-2 12 0 17" stroke="black" stroke-opacity=".16" stroke-width="1.500" stroke-linecap="round"/>
      <g clip-path="url(#ga-s-clip)"><path class="glint" d="M52 40h14l-12 46H40z" fill="white" opacity=".75"/></g>
    </g>
  </svg>
{:else if id === 'mafia'}
  <svg aria-hidden="true" viewBox="0 0 200 200" fill="none">
    <defs>
      <radialGradient id="ga-m-halo" cx=".5" cy=".5" r=".5"><stop offset=".5" stop-color="white" stop-opacity=".2"/><stop offset="1" stop-color="white" stop-opacity="0"/></radialGradient>
      <radialGradient id="ga-m-moon" cx=".3" cy=".3" r=".8"><stop stop-color="white"/><stop offset=".55" stop-color="rgb(214,214,222)"/><stop offset="1" stop-color="rgb(140,140,150)"/></radialGradient>
      <radialGradient id="ga-m-night" cx=".5" cy=".5" r=".5"><stop offset=".86" stop-color="rgb(9,9,11)"/><stop offset="1" stop-color="rgb(9,9,11)" stop-opacity="0"/></radialGradient>
      <linearGradient id="ga-m-city" x1="0" y1="0" x2="0" y2="1"><stop stop-color="rgb(58,58,64)"/><stop offset=".45" stop-color="rgb(20,20,23)"/><stop offset=".9" stop-color="rgb(12,12,14)" stop-opacity="0"/></linearGradient>
      <linearGradient id="ga-m-back" x1="0" y1="0" x2="0" y2="1"><stop stop-color="rgb(30,30,34)"/><stop offset=".8" stop-color="rgb(30,30,34)" stop-opacity="0"/></linearGradient>
      <linearGradient id="ga-m-side" x1="0" y1="0" x2="1" y2="0"><stop stop-color="white" stop-opacity="0"/><stop offset=".2" stop-color="white"/><stop offset=".84" stop-color="white"/><stop offset="1" stop-color="white" stop-opacity="0"/></linearGradient>
      <mask id="ga-m-fade" maskUnits="userSpaceOnUse" x="0" y="80" width="200" height="120"><rect y="80" width="200" height="120" fill="url(#ga-m-side)"/></mask>
      <linearGradient id="ga-m-edge" x1="0" y1="0" x2="1" y2="0"><stop stop-color="white" stop-opacity=".1"/><stop offset=".5" stop-color="white" stop-opacity=".6"/><stop offset="1" stop-color="white" stop-opacity=".1"/></linearGradient>
      <clipPath id="ga-m-disc"><circle cx="112" cy="72" r="50"/></clipPath>
      <radialGradient id="ga-m-lamp" cx=".5" cy=".5" r=".5"><stop stop-color="white" stop-opacity=".5"/><stop offset="1" stop-color="white" stop-opacity="0"/></radialGradient>
    </defs>
    <g fill="white"><circle class="star" cx="26" cy="34" r="1.400"/><circle cx="58" cy="78" r="1" opacity=".5"/><circle class="star late" cx="176" cy="26" r="1.200"/><circle cx="184" cy="96" r="1" opacity=".5"/><circle cx="40" cy="108" r=".9" opacity=".4"/><circle cx="70" cy="20" r=".9" opacity=".6"/></g>
    <!-- the moon: a lit ball, the night taking most of it -->
    <circle cx="112" cy="72" r="78" fill="url(#ga-m-halo)"/>
    <circle cx="112" cy="72" r="50" fill="url(#ga-m-moon)"/>
    <g fill="black" opacity=".09"><circle cx="88" cy="58" r="9"/><circle cx="80" cy="88" r="5"/><circle cx="98" cy="102" r="7"/><circle cx="76" cy="72" r="3"/></g>
    <circle cx="137" cy="60" r="56" fill="url(#ga-m-night)" clip-path="url(#ga-m-disc)"/>
    <circle cx="112" cy="72" r="49.500" stroke="white" stroke-opacity=".2"/>
    <!-- the city asleep -->
    <g mask="url(#ga-m-fade)">
      <path d="M0 200v-70h12v-12h16v18h20v-40h14v-8h10v8h8v44h30v-30h18v-12h12v12h8v34h22v-26h16v-10h14v92z" fill="url(#ga-m-back)"/>
      <path d="M0 200v-52h22v-16h20v10h14v-34h26v26h12v-14h10v-10h18v30h14v-22h24v14h12v-20h18v24h10v64z" fill="url(#ga-m-city)"/>
      <path d="M0 148h22v-16h20v10h14v-34h26v26h12v-14h10v-10h18v30h14v-22h24v14h12v-20h18v24h10" stroke="url(#ga-m-edge)" stroke-width="1"/>
      <g fill="white" opacity=".14"><rect x="62" y="116" width="5" height="7" rx="1"/><rect x="72" y="130" width="5" height="7" rx="1"/><rect x="28" y="140" width="5" height="7" rx="1"/><rect x="110" y="118" width="5" height="7" rx="1"/><rect x="152" y="128" width="5" height="7" rx="1"/><rect x="178" y="142" width="5" height="7" rx="1"/><rect x="142" y="150" width="5" height="7" rx="1"/><rect x="8" y="158" width="5" height="7" rx="1"/><rect x="186" y="124" width="5" height="7" rx="1"/></g>
    </g>
    <!-- one window awake -->
    <g class="lamp"><circle cx="74.500" cy="119.500" r="14" fill="url(#ga-m-lamp)"/><rect x="72" y="116" width="5" height="7" rx="1" fill="white"/></g>
  </svg>
{:else if id === 'alias'}
  <svg aria-hidden="true" viewBox="0 0 200 200" fill="none">
    <defs>
      <linearGradient id="ga-a-glass" x1="0" y1="0" x2="1" y2="1"><stop stop-color="white" stop-opacity=".26"/><stop offset=".6" stop-color="white" stop-opacity=".05"/><stop offset="1" stop-color="white" stop-opacity=".14"/></linearGradient>
      <linearGradient id="ga-a-rim" x1="0" y1="0" x2="1" y2="1"><stop stop-color="white" stop-opacity=".95"/><stop offset=".5" stop-color="white" stop-opacity=".14"/><stop offset="1" stop-color="white" stop-opacity=".5"/></linearGradient>
      <linearGradient id="ga-a-pearl" x1=".1" y1="0" x2=".9" y2="1"><stop stop-color="white"/><stop offset=".6" stop-color="rgb(218,218,226)"/><stop offset="1" stop-color="rgb(136,136,146)"/></linearGradient>
      <radialGradient id="ga-a-fall" cx=".5" cy=".5" r=".5"><stop stop-color="black" stop-opacity=".7"/><stop offset="1" stop-color="black" stop-opacity="0"/></radialGradient>
    </defs>
    <!-- the word that can't be said: glass, struck out -->
    <path d="M44 22h84a26 26 0 0 1 26 26v38a26 26 0 0 1-26 26H66l-28 22v-24a26 26 0 0 1-20-25V48a26 26 0 0 1 26-26z" fill="url(#ga-a-glass)" stroke="url(#ga-a-rim)" stroke-width="1.300"/>
    <g fill="white"><rect x="40" y="48" width="78" height="11" rx="5.500" opacity=".5"/><rect x="40" y="70" width="46" height="11" rx="5.500" opacity=".26"/></g>
    <!-- the one guessing: a solid thing in front, its dots alive -->
    <ellipse cx="128" cy="140" rx="70" ry="48" fill="url(#ga-a-fall)"/>
    <path d="M94 90h66a24 24 0 0 1 24 24v30a24 24 0 0 1-19 23.500V188l-25-20H94a24 24 0 0 1-24-24v-30a24 24 0 0 1 24-24z" fill="url(#ga-a-pearl)"/>
    <path d="M94 91.500h66a22.500 22.500 0 0 1 22 18" stroke="white" stroke-width="1.500" stroke-linecap="round" opacity=".9"/>
    <g fill="rgb(14,14,16)"><circle class="dot" cx="103" cy="129" r="7"/><circle class="dot d2" cx="127" cy="129" r="7"/><circle class="dot d3" cx="151" cy="129" r="7"/></g>
  </svg>
{:else if id === 'chess'}
  <svg aria-hidden="true" viewBox="0 0 200 200" fill="none">
    <defs>
      <linearGradient id="ga-c-metal" x1=".15" y1="0" x2=".85" y2="1"><stop stop-color="white"/><stop offset=".45" stop-color="rgb(210,210,218)"/><stop offset="1" stop-color="rgb(104,104,114)"/></linearGradient>
      <radialGradient id="ga-c-fall" cx=".5" cy=".5" r=".5"><stop stop-color="black" stop-opacity=".85"/><stop offset="1" stop-color="black" stop-opacity="0"/></radialGradient>
      <clipPath id="ga-c-clip"><path d="M22 10c10.500 1 16.500 8 16 29H15c0-9 10-6.500 8-21"/><path d="M24 18c.380 2.910-5.550 7.370-8 9-3 2-2.820 4.340-5 4-1.042-.940 1.410-3.040 0-3-1 0 .190 1.230-1 2-1 0-4.003 1-4-4 0-2 6-12 6-12s1.890-1.900 2-3.500c-.730-.994-.500-2-.500-3 1-1 3 2.500 3 2.500h2s.780-1.992 2.500-3c1 0 1 3 1 3"/></clipPath>
    </defs>
    <!-- the board, running off into the dark -->
    <g fill="white"><path opacity="0.62" d="M-60 205L-20 205L14.300 172L-14.300 172z"/><path opacity="0.62" d="M20 205L60 205L71.400 172L42.900 172z"/><path opacity="0.62" d="M100 205L140 205L128.600 172L100 172z"/><path opacity="0.62" d="M180 205L220 205L185.700 172L157.100 172z"/><path opacity="0.51" d="M14.300 172L42.900 172L55.600 153.700L33.300 153.700z"/><path opacity="0.51" d="M71.400 172L100 172L100 153.700L77.800 153.700z"/><path opacity="0.51" d="M128.600 172L157.100 172L144.400 153.700L122.200 153.700z"/><path opacity="0.51" d="M185.700 172L214.300 172L188.900 153.700L166.700 153.700z"/><path opacity="0.39" d="M11.100 153.700L33.300 153.700L45.500 142L27.300 142z"/><path opacity="0.39" d="M55.600 153.700L77.800 153.700L81.800 142L63.600 142z"/><path opacity="0.39" d="M100 153.700L122.200 153.700L118.200 142L100 142z"/><path opacity="0.39" d="M144.400 153.700L166.700 153.700L154.500 142L136.400 142z"/><path opacity="0.27" d="M45.500 142L63.600 142L69.200 133.900L53.800 133.900z"/><path opacity="0.27" d="M81.800 142L100 142L100 133.900L84.600 133.900z"/><path opacity="0.27" d="M118.200 142L136.400 142L130.800 133.900L115.400 133.900z"/><path opacity="0.27" d="M154.500 142L172.700 142L161.500 133.900L146.200 133.900z"/><path opacity="0.16" d="M38.500 133.900L53.800 133.900L60 128L46.700 128z"/><path opacity="0.16" d="M69.200 133.900L84.600 133.900L86.700 128L73.300 128z"/><path opacity="0.16" d="M100 133.900L115.400 133.900L113.300 128L100 128z"/><path opacity="0.16" d="M130.800 133.900L146.200 133.900L140 128L126.700 128z"/></g>
    <ellipse cx="104" cy="170" rx="64" ry="12" fill="url(#ga-c-fall)"/>
    <!-- the knight: polished, a glint crossing it -->
    <g transform="translate(13 18) scale(3.9)">
      <g fill="url(#ga-c-metal)">
        <path d="M22 10c10.500 1 16.500 8 16 29H15c0-9 10-6.500 8-21"/>
        <path d="M24 18c.380 2.910-5.550 7.370-8 9-3 2-2.820 4.340-5 4-1.042-.940 1.410-3.040 0-3-1 0 .190 1.230-1 2-1 0-4.003 1-4-4 0-2 6-12 6-12s1.890-1.900 2-3.500c-.730-.994-.500-2-.500-3 1-1 3 2.500 3 2.500h2s.780-1.992 2.500-3c1 0 1 3 1 3"/>
      </g>
      <path d="M24.500 10.400c8.500 1.800 11.300 9.600 11.500 28.600" stroke="black" stroke-opacity=".22" stroke-width=".7" stroke-linecap="round"/>
      <circle cx="12.600" cy="17" r=".95" fill="rgb(14,14,16)"/>
      <g clip-path="url(#ga-c-clip)"><path class="glint" d="M2 0h6L-2 42h-6z" fill="white" opacity=".8"/></g>
    </g>
  </svg>
{/if}

<style>
  svg { width: 100%; height: 100%; overflow: visible; }
  /* the life inside: a glint crossing the polished thing now and then; a window, two stars, the guesser's dots */
  .glint, .star, .lamp, .dot { animation-play-state: var(--sheet-loop, running); }
  .glint { transform: translateX(-40px); animation: glint 6.5s 0.9s var(--ease) infinite; }
  .star { animation: breathe 4.2s ease-in-out infinite; }
  .star.late { animation-delay: -2.1s; }
  .lamp { animation: breathe 5.6s -1s ease-in-out infinite reverse; }
  .dot { animation: think 1.8s ease-in-out infinite; }
  .d2 { animation-delay: 0.2s; }
  .d3 { animation-delay: 0.4s; }
  @keyframes glint { 0%, 70% { transform: translateX(-40px); } 100% { transform: translateX(130px); } }
  @keyframes breathe { 50% { opacity: 0.35; } }
  @keyframes think { 0%, 60%, 100% { opacity: 1; } 30% { opacity: 0.25; } }
  @media (prefers-reduced-motion: reduce) { .glint, .star, .lamp, .dot { animation: none; } }
</style>
