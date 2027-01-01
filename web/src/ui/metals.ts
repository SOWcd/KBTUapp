// The awards' metals (ui/Medal's level plate, ui/Pin, ui/Shield): the bezel's reflection as six stops round the light, then the
// metal's highlight, body, shade and deepest tone.
export const METALS = {
  b: { rim: ['rgb(255, 226, 194)', 'rgb(216, 148, 98)', 'rgb(160, 92, 52)', 'rgb(84, 42, 20)', 'rgb(176, 106, 64)', 'rgb(236, 178, 130)'], hi: 'rgb(255, 232, 206)', body: 'rgb(210, 140, 92)', lo: 'rgb(136, 74, 40)', deep: 'rgb(56, 28, 12)' },
  s: { rim: ['rgb(255, 255, 255)', 'rgb(214, 222, 236)', 'rgb(150, 162, 184)', 'rgb(84, 94, 118)', 'rgb(168, 178, 198)', 'rgb(236, 240, 248)'], hi: 'rgb(255, 255, 255)', body: 'rgb(206, 214, 230)', lo: 'rgb(122, 134, 158)', deep: 'rgb(40, 48, 68)' },
  g: { rim: ['rgb(255, 246, 206)', 'rgb(246, 208, 108)', 'rgb(206, 154, 48)', 'rgb(126, 82, 14)', 'rgb(218, 168, 62)', 'rgb(252, 226, 144)'], hi: 'rgb(255, 247, 214)', body: 'rgb(240, 198, 96)', lo: 'rgb(168, 116, 28)', deep: 'rgb(74, 46, 6)' },
  // legend: anodised titanium, the one metal with colour of its own
  l: { rim: ['rgb(232, 240, 255)', 'rgb(124, 204, 240)', 'rgb(110, 98, 216)', 'rgb(36, 24, 84)', 'rgb(188, 106, 198)', 'rgb(250, 208, 172)'], hi: 'rgb(255, 255, 255)', body: 'rgb(206, 198, 248)', lo: 'rgb(112, 92, 200)', deep: 'rgb(26, 16, 66)' },
};
export type Metal = keyof typeof METALS;
