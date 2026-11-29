const DOOR_LATE = 6 * 3600; // server/kbtu/logic/core.py, also needed by offline tickets

type EventTime = { startsAt: number; endsAt: number | null };

export const endOf = (e: EventTime): number => e.endsAt ?? e.startsAt + DOOR_LATE;

export const isLive = (e: EventTime, now: number): boolean => e.startsAt <= now && now < endOf(e);
