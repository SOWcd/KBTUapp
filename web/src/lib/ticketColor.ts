import { clubLook, type Skin } from './awards';

// Hand-drawn lanyards' ticket backgrounds; template lanyards use their middle background stop.
const bases: Partial<Record<Skin, string>> = {
  cheer: '#181a34', knights: '#143270', moments: '#3a2116', faces: '#160c22', studex: '#10275a',
};

/** The ticket body and its QR must start from the same colour, including a club's override of the event tint. */
export function ticketColor(tint: string, skin: Skin | null): string {
  return skin ? clubLook(skin)?.bg[1] ?? bases[skin] ?? tint : tint;
}
