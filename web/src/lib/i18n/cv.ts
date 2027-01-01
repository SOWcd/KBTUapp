// CV words stay with Profile and its sheets, out of the app’s first bundle.
import { i18n } from './index.svelte';

const words = {
  education: ["Образование", "Білім", "Education"],
  experience: ["Опыт", "Тәжірибе", "Experience"],
  skills: ["Навыки", "Дағдылар", "Skills"],
  languages: ["Языки", "Тілдер", "Languages"],
  resume: ["Резюме", "Түйіндеме", "CV"],
  hideCv: ["Скрыть резюме", "Түйіндемені жасыру", "Hide CV"],
  hiddenCv: ["Резюме скрыто", "Түйіндеме жасырылды", "CV hidden"],
  unavailableCv: ["Резюме больше недоступно", "Түйіндеме енді қолжетімді емес", "CV is no longer available"],
} as const;
const index = { ru: 0, kk: 1, en: 2 } as const;

export const cw = (key: keyof typeof words): string => words[key][index[i18n.lang]];
