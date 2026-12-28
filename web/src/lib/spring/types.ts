/** Screen handoff types. Type-only imports add no startup bytes. */
export type SpringMeeting = {
  weekday: number;
  begins: string;
  ends: string;
  kind: 'lecture' | 'practice' | 'lab';
  room: string;
  teacher: string;
};
export type SpringOption = {
  id: number;
  term: string;
  code: string;
  subject: string;
  group: string;
  meetings: SpringMeeting[];
};
export type SpringPlan = {
  term: string;
  subjects: string[];
  main: number[];
  spare: number[];
  options: SpringOption[];
  invalid: number[];
  review: string;
  replace: string | null;
  consent: boolean;
};
export type SpringOptionInput = Omit<SpringOption, 'id'> & { consent?: 'spring1' };
export type SpringPlanInput = Pick<SpringPlan, 'subjects' | 'main' | 'spare'> & { consent?: 'spring1' };
export type SpringApplyInput = Pick<SpringPlan, 'review' | 'replace'> & { consent?: 'spring1' };
