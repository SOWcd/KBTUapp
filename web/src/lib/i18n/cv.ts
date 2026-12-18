// CV words stay with Profile and its sheets, out of the app’s first bundle.
import { i18n } from './index.svelte';

const words = {
  title: ["Моё резюме", "Менің түйіндемем", "My CV"],
  education: ["Образование", "Білім", "Education"],
  experience: ["Опыт", "Тәжірибе", "Experience"],
  skills: ["Навыки", "Дағдылар", "Skills"],
  languages: ["Языки", "Тілдер", "Languages"],
  kbtu: ["Казахстанско-Британский технический университет", "Қазақстан-Британ техникалық университеті", "Kazakh-British Technical University"],
  startDate: ["Начало", "Басталуы", "Start date"],
  endDate: ["Окончание", "Аяқталуы", "End date"],
  month: ["Месяц", "Ай", "Month"],
  year: ["Год", "Жыл", "Year"],
  present: ["По настоящее время", "Қазіргі уақытқа дейін", "Present"],
  clearDate: ["Убрать дату", "Күнді өшіру", "Clear date"],
  cvDateOrder: ["Окончание должно быть не раньше начала.", "Аяқталу күні басталу күнінен ерте болмауы керек.", "The end date must be on or after the start date."],
  native: ["Родной", "Ана тілі", "Native"],
  resume: ["Резюме", "Түйіндеме", "CV"],
  attach: ["С резюме", "Түйіндемемен", "With CV"],
  attachTitle: ["Отправить заявку с резюме?", "Сұрауды түйіндемемен жіберу керек пе?", "Send the request with your CV?"],
  attachText: ["Разрешить получателю открыть резюме с контактами в вашем профиле? Доступ действует, пока заявка ждёт ответа, до 30 дней. Скрыть резюме можно в «Друзьях».", "Алушыға профиліңізден байланыс деректері бар түйіндемені ашуға рұқсат бересіз бе? Рұқсат сұрауға жауап берілгенге дейін, 30 күннен асырмай қолданылады. Түйіндемені «Достар» бөлімінде жасыруға болады.", "Allow the recipient to open your CV, including contact details, on your profile? Access lasts while the request is pending, for up to 30 days. You can hide your CV in Friends."],
  sendCv: ["Отправить с резюме", "Түйіндемемен жіберу", "Send with CV"],
  hideCv: ["Скрыть резюме", "Түйіндемені жасыру", "Hide CV"],
  hiddenCv: ["Резюме скрыто", "Түйіндеме жасырылды", "CV hidden"],
  unavailableCv: ["Резюме больше недоступно", "Түйіндеме енді қолжетімді емес", "CV is no longer available"],
} as const;
const index = { ru: 0, kk: 1, en: 2 } as const;

export const cw = (key: keyof typeof words): string => words[key][index[i18n.lang]];

// Common CV languages, shown in the app's language.
const languages = {
  kk: ["Казахский", "Қазақ тілі", "Kazakh"],
  ru: ["Русский", "Орыс тілі", "Russian"],
  en: ["Английский", "Ағылшын тілі", "English"],
  ar: ["Арабский", "Араб тілі", "Arabic"],
  az: ["Азербайджанский", "Әзербайжан тілі", "Azerbaijani"],
  de: ["Немецкий", "Неміс тілі", "German"],
  es: ["Испанский", "Испан тілі", "Spanish"],
  fa: ["Персидский", "Парсы тілі", "Persian"],
  fr: ["Французский", "Француз тілі", "French"],
  hi: ["Хинди", "Хинди", "Hindi"],
  it: ["Итальянский", "Итальян тілі", "Italian"],
  ja: ["Японский", "Жапон тілі", "Japanese"],
  ko: ["Корейский", "Корей тілі", "Korean"],
  ky: ["Кыргызский", "Қырғыз тілі", "Kyrgyz"],
  mn: ["Монгольский", "Моңғол тілі", "Mongolian"],
  nl: ["Нидерландский", "Нидерланд тілі", "Dutch"],
  pl: ["Польский", "Поляк тілі", "Polish"],
  pt: ["Португальский", "Португал тілі", "Portuguese"],
  tg: ["Таджикский", "Тәжік тілі", "Tajik"],
  tk: ["Туркменский", "Түрікмен тілі", "Turkmen"],
  tr: ["Турецкий", "Түрік тілі", "Turkish"],
  tt: ["Татарский", "Татар тілі", "Tatar"],
  ug: ["Уйгурский", "Ұйғыр тілі", "Uyghur"],
  uk: ["Украинский", "Украин тілі", "Ukrainian"],
  ur: ["Урду", "Урду", "Urdu"],
  uz: ["Узбекский", "Өзбек тілі", "Uzbek"],
  zh: ["Китайский", "Қытай тілі", "Chinese"],
} as const;

export const cvLevelName = (level: string): string => level === 'native' ? cw('native') : level;

export function cvLanguageName(code: string): string {
  return Object.prototype.hasOwnProperty.call(languages, code) ? languages[code as keyof typeof languages][index[i18n.lang]] : code;
}
