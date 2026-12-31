/** Screen handoff types. Type-only imports add no startup bytes. */
export type SpringMeeting = {
  weekday: number;
  begins: string;
  ends: string;
  kind: 'lecture' | 'practice' | 'lab';
  room: string;
  teacher?: string;
};
export type SpringOption = {
  id: number;
  term: string;
  code: string;
  subject: string;
  group: string;
  official: boolean;
  meetings: SpringMeeting[];
};
export type SpringPlan = {
  term: string;
  subjects: string[];
  main: number[];
  spare: number[];
  options: SpringOption[];
  invalid: number[];
  revision: number;
  review: string;
  replace: string | null;
  /** my own first day of the term while it is still ahead (YYYY-MM-DD), else null */
  from: string | null;
  consent: boolean;
};
export type SpringOptionInput = Omit<SpringOption, 'id' | 'official' | 'meetings'> & { meetings: Omit<SpringMeeting, 'teacher'>[]; consent?: 'spring1' };
export type SpringPlanInput = Pick<SpringPlan, 'subjects' | 'main' | 'spare' | 'revision'> & { consent?: 'spring1' };
export type SpringApplyInput = Pick<SpringPlan, 'review' | 'replace'> & { consent?: 'spring1' };
