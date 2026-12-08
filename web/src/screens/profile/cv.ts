import { cw, cvLanguageName, cvLevelName } from '../../lib/i18n/cv';
import { cvProgramGroups, cvProgramName } from '../../lib/i18n/cvPrograms';
import { i18n } from '../../lib/i18n/index.svelte';
import type { SharedCv } from '../../lib/api';
import { schoolOf } from '../../lib/short';

export const FIELDS = {
  basics: ['name', 'headline', 'email', 'phone'],
  education: ['institution', 'qualification', 'period'],
  experience: ['role', 'organization', 'period', 'description'],
  skills: ['skill'],
  languages: ['language', 'level'],
} as const;

export type CvForm = keyof typeof FIELDS;
export type CvSection = Exclude<CvForm, 'basics'>;
export type CvField = (typeof FIELDS)[CvForm][number];
export type CvEntry = Partial<Record<CvField, string>> & { kbtu?: true; kbtuProgram?: string; periodStart?: string; periodEnd?: string };
export type CvDraft = { basics: CvEntry; items: Record<CvSection, CvEntry[]> };

export const SECTIONS: CvSection[] = ['education', 'experience', 'skills', 'languages'];
export const FRIEND_CV_CONSENT = 'friend_cv1';
export const ADD = {
  education: 'addEducation',
  experience: 'addExperience',
  skills: 'addSkills',
  languages: 'addLanguages',
} as const;

export function cvMonth(value?: string): string {
  if (!value) return '';
  if (value === 'present') return cw('present');
  const [year, month] = value.split('-').map(Number);
  return new Intl.DateTimeFormat(i18n.lang, { month: 'short', year: 'numeric' }).format(new Date(year, month - 1, 1));
}

function period(entry: CvEntry): string {
  return [cvMonth(entry.periodStart), cvMonth(entry.periodEnd)].filter(Boolean).join(' – ') || entry.period || '';
}

export function entryLines(section: CvSection, entry: CvEntry, kbtu: string) {
  if (section === 'languages') return { title: cvLanguageName(entry.language ?? ''), sub: cvLevelName(entry.level ?? ''), description: '' };
  const [first, ...rest] = FIELDS[section];
  return {
    title: entry.kbtu ? kbtu : entry[first] ?? '',
    sub: rest.filter((field) => field !== 'description')
      .map((field) => field === 'period' ? period(entry)
        : field === 'qualification' && entry.kbtuProgram ? cvProgramName(entry.kbtuProgram) ?? entry[field] : entry[field])
      .filter(Boolean).join(' · '),
    description: entry.description ?? '',
  };
}

export function cvDocument(draft: CvDraft): SharedCv {
  return {
    name: draft.basics.name ?? '',
    headline: draft.basics.headline ?? '',
    contacts: [draft.basics.email, draft.basics.phone].filter(Boolean).join(' · '),
    sections: SECTIONS.filter((key) => draft.items[key].length).map((key) => ({
      key, items: draft.items[key].map((entry) => entryLines(key, entry, cw('kbtu'))),
    })),
  };
}

/** The career picker's schools with tracks (ISE together with its University of London programmes). `home` marks the
 *  school the profile already has, so the picker opens on its programmes instead of asking for the school again. */
export function careerSchools(tracks: readonly string[], selected: readonly string[], mySchool: string | null | undefined) {
  const home = schoolOf(mySchool)?.slug;
  return cvProgramGroups.filter((group) => group.id !== 'ise-uol').map((group) => {
    const source = group.id === 'ise' ? cvProgramGroups.filter((item) => item.id === 'ise' || item.id === 'ise-uol') : [group];
    const programmes = source.flatMap((item) => item.programs.map(([id]) => id)).filter((id) => tracks.includes(id));
    return { id: group.id, name: group.school, programmes, picked: programmes.filter((id) => selected.includes(id)), home: group.id === home };
  }).filter((group) => group.programmes.length);
}

/** The September a student in year `course` started (YYYY-MM): the CV's KBTU period, prefilled from the profile. */
export function studySince(course: number | null | undefined, today = new Date()): string | undefined {
  if (!course || course < 1) return undefined;
  const year = today.getFullYear() - (today.getMonth() < 8 ? 1 : 0) - (course - 1); // the academic year starts in September
  return `${year}-09`;
}
