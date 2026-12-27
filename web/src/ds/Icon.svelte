<script module lang="ts">
  // The only door to the icon set (DESIGN.md §8). Lucide, the repo's set; Fill weight = the outline filled.
  import ArrowLeft from '@lucide/svelte/icons/arrow-left';
  import Bell from '@lucide/svelte/icons/bell';
  import Bookmark from '@lucide/svelte/icons/bookmark';
  import Calendar from '@lucide/svelte/icons/calendar';
  import CalendarPlus from '@lucide/svelte/icons/calendar-plus';
  import Check from '@lucide/svelte/icons/check';
  import ChevronDown from '@lucide/svelte/icons/chevron-down';
  import ChevronRight from '@lucide/svelte/icons/chevron-right';
  import Ellipsis from '@lucide/svelte/icons/ellipsis';
  import GraduationCap from '@lucide/svelte/icons/graduation-cap';
  import Heart from '@lucide/svelte/icons/heart';
  import House from '@lucide/svelte/icons/house';
  import Image from '@lucide/svelte/icons/image';
  import Languages from '@lucide/svelte/icons/languages';
  import Layers from '@lucide/svelte/icons/layers';
  import Map from '@lucide/svelte/icons/map';
  import MapPin from '@lucide/svelte/icons/map-pin';
  import MessageCircle from '@lucide/svelte/icons/message-circle';
  import MessagesSquare from '@lucide/svelte/icons/messages-square';
  import Moon from '@lucide/svelte/icons/moon';
  import Plus from '@lucide/svelte/icons/plus';
  import Search from '@lucide/svelte/icons/search';
  import Send from '@lucide/svelte/icons/send';
  import Settings from '@lucide/svelte/icons/settings';
  import Share from '@lucide/svelte/icons/share';
  import Sun from '@lucide/svelte/icons/sun';
  import Ticket from '@lucide/svelte/icons/ticket';
  import Users from '@lucide/svelte/icons/users';
  import X from '@lucide/svelte/icons/x';

  // a name is added here when a screen needs it
  export const ICONS = { 'arrow-left': ArrowLeft, bell: Bell, bookmark: Bookmark, calendar: Calendar, 'calendar-plus': CalendarPlus, check: Check, 'chevron-down': ChevronDown,
    'chevron-right': ChevronRight, more: Ellipsis, graduation: GraduationCap, heart: Heart, house: House, image: Image, languages: Languages, layers: Layers, map: Map, 'map-pin': MapPin,
    reply: MessageCircle, forum: MessagesSquare, moon: Moon, plus: Plus, search: Search, send: Send, settings: Settings, share: Share,
    sun: Sun, ticket: Ticket, users: Users, x: X };
  export type IconName = keyof typeof ICONS;
  export type IconSize = 's' | 'm' | 'l' | 'xl';
</script>

<script lang="ts">
  let { name, size = 'l', fill = false, label }: { name: IconName; size?: IconSize; fill?: boolean; label?: string } = $props();
  const Glyph = $derived(ICONS[name]);
</script>

<span class="icon {size}" role={label ? 'img' : undefined} aria-label={label} aria-hidden={label ? undefined : 'true'}>
  <Glyph size="100%" fill={fill ? 'currentColor' : 'none'} />
</span>

<style>
  .icon { display: inline-flex; flex: none; color: currentColor; }
  .icon :global(svg) { width: 100%; height: 100%; }
  .s { width: var(--icon-s); height: var(--icon-s); }
  .m { width: var(--icon-m); height: var(--icon-m); }
  .l { width: var(--icon-l); height: var(--icon-l); }
  .xl { width: var(--icon-xl); height: var(--icon-xl); }
</style>
