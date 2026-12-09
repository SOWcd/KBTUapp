// CV words stay with Profile and its sheets, out of the app’s first bundle.
import { i18n } from './index.svelte';

const words = {
  career: ["Карьера", "Мансап", "Career"],
  build: ["Создать резюме", "Түйіндеме жасау", "Build my CV"],
  continue: ["Редактировать резюме", "Түйіндемені өңдеу", "Edit my CV"],
  profileSub: ["Для стажировок и работы", "Тағылымдама мен жұмысқа", "For internships and work"],
  title: ["Моё резюме", "Менің түйіндемем", "My CV"],
  consentTitle: ["Начать черновик", "Нобай жасау", "Start a draft"],
  consent: ["Подставим имя и данные об учёбе в КБТУ из профиля. Черновик останется в открытом приложении до перезапуска. PDF создаётся на вашем устройстве.", "Профильден атыңыз бен ҚБТУ-дағы оқу деректерін аламыз. Нобай қолданба қайта іске қосылғанға дейін сақталады. PDF құрылғыңызда жасалады.", "We’ll use your name and KBTU study details from your profile. The draft stays in the open app until it restarts. The PDF is generated on your device."],
  start: ["Создать черновик", "Нобай жасау", "Create draft"],
  basics: ["Имя и контакты", "Аты-жөні мен байланыс деректері", "Name and contact details"],
  education: ["Образование", "Білім", "Education"],
  experience: ["Опыт", "Тәжірибе", "Experience"],
  skills: ["Навыки", "Дағдылар", "Skills"],
  languages: ["Языки", "Тілдер", "Languages"],
  addEducation: ["Добавить образование", "Білім қосу", "Add education"],
  addExperience: ["Добавить опыт", "Тәжірибе қосу", "Add experience"],
  addSkills: ["Добавить навык", "Дағды қосу", "Add a skill"],
  addLanguages: ["Добавить язык", "Тіл қосу", "Add a language"],
  edit: ["Редактировать запись", "Жазбаны өңдеу", "Edit entry"],
  kbtu: ["Казахстанско-Британский технический университет", "Қазақстан-Британ техникалық университеті", "Kazakh-British Technical University"],
  kbtuShort: ["КБТУ", "ҚБТУ", "KBTU"],
  fromProfile: ["Из профиля", "Профильден", "From your profile"],
  name: ["Имя и фамилия", "Аты-жөні", "Full name"],
  headline: ["Профессия или желаемая роль", "Мамандық немесе қалаған қызмет", "Profession or target role"],
  email: ["Электронная почта", "Электрондық пошта", "Email"],
  phone: ["Телефон", "Телефон", "Phone"],
  institution: ["Учебное заведение", "Оқу орны", "School or university"],
  qualification: ["Программа или специальность", "Бағдарлама немесе мамандық", "Programme or qualification"],
  chooseProgram: ["Выбрать специальность КБТУ", "ҚБТУ мамандығын таңдау", "Choose a KBTU programme"],
  kbtuPrograms: ["Программы бакалавриата КБТУ", "ҚБТУ бакалавриат бағдарламалары", "KBTU undergraduate programmes"],
  searchProgram: ["Найти специальность", "Мамандықты іздеу", "Find a programme"],
  noPrograms: ["Специальность не найдена", "Мамандық табылмады", "No matching programme"],
  period: ["Период", "Кезең", "Dates"],
  startDate: ["Начало", "Басталуы", "Start date"],
  endDate: ["Окончание", "Аяқталуы", "End date"],
  month: ["Месяц", "Ай", "Month"],
  year: ["Год", "Жыл", "Year"],
  present: ["По настоящее время", "Қазіргі уақытқа дейін", "Present"],
  clearDate: ["Убрать дату", "Күнді өшіру", "Clear date"],
  cvDateOrder: ["Окончание должно быть не раньше начала.", "Аяқталу күні басталу күнінен ерте болмауы керек.", "The end date must be on or after the start date."],
  role: ["Должность или стажировка", "Қызмет немесе тағылымдама", "Role or internship"],
  organization: ["Компания или организация", "Компания немесе ұйым", "Company or organisation"],
  description: ["Обязанности и достижения", "Міндеттер мен жетістіктер", "Responsibilities and achievements"],
  skill: ["Навык", "Дағды", "Skill"],
  language: ["Язык", "Тіл", "Language"],
  level: ["Уровень", "Деңгей", "Level"],
  allLanguages: ["Все языки", "Барлық тілдер", "All languages"],
  searchLanguage: ["Найти язык", "Тілді іздеу", "Find a language"],
  noLanguages: ["Язык не найден", "Тіл табылмады", "No matching language"],
  native: ["Родной", "Ана тілі", "Native"],
  preview: ["Предпросмотр", "Алдын ала қарау", "Preview"],
  resume: ["Резюме", "Түйіндеме", "CV"],
  attach: ["С резюме", "Түйіндемемен", "With CV"],
  attachTitle: ["Отправить заявку с резюме?", "Сұрауды түйіндемемен жіберу керек пе?", "Send the request with your CV?"],
  attachText: ["Разрешить получателю открыть резюме с контактами в вашем профиле? Доступ действует, пока заявка ждёт ответа, до 30 дней. Скрыть резюме можно в «Друзьях».", "Алушыға профиліңізден байланыс деректері бар түйіндемені ашуға рұқсат бересіз бе? Рұқсат сұрауға жауап берілгенге дейін, 30 күннен асырмай қолданылады. Түйіндемені «Достар» бөлімінде жасыруға болады.", "Allow the recipient to open your CV, including contact details, on your profile? Access lasts while the request is pending, for up to 30 days. You can hide your CV in Friends."],
  sendCv: ["Отправить с резюме", "Түйіндемемен жіберу", "Send with CV"],
  hideCv: ["Скрыть резюме", "Түйіндемені жасыру", "Hide CV"],
  hiddenCv: ["Резюме скрыто", "Түйіндеме жасырылды", "CV hidden"],
  unavailableCv: ["Резюме больше недоступно", "Түйіндеме енді қолжетімді емес", "CV is no longer available"],
  savePdf: ["Сохранить PDF", "PDF сақтау", "Save PDF"],
  pdfError: ["Не удалось подготовить PDF. Попробуйте ещё раз.", "PDF дайындау мүмкін болмады. Қайта көріңіз.", "Couldn’t prepare the PDF. Try again."],
  copy: ["Скопировать резюме", "Түйіндемені көшіру", "Copy CV"],
  copied: ["Резюме скопировано", "Түйіндеме көшірілді", "CV copied"],
  noPdf: ["В этой версии Telegram можно скопировать текст резюме.", "Telegram-ның бұл нұсқасында түйіндеме мәтінін көшіруге болады.", "You can copy the CV text in this version of Telegram."],
  selectText: ["Нажмите и удерживайте текст резюме, чтобы выделить и скопировать его.", "Түйіндеме мәтінін белгілеу және көшіру үшін оны басып тұрыңыз.", "Touch and hold the CV text to select and copy it."],
  remove: ["Удалить запись", "Жазбаны жою", "Remove entry"],
  suggestedPeople: ["Рекомендации", "Ұсыныстар", "Suggested people"],
  careerPeople: ["Карьерные знакомства", "Кәсіби таныстық", "Career connections"],
  careerTrack: ["Специальности", "Мамандықтар", "Programmes"],
  chooseTrack: ["Выбрать специальности", "Мамандықтарды таңдау", "Choose programmes"],
  chooseSchool: ["Выбрать школу", "Мектепті таңдау", "Choose a school"],
  addSchool: ["Добавить школу", "Мектеп қосу", "Add a school"],
  peopleOn: ["Включить рекомендации", "Ұсыныстарды қосу", "Turn on suggestions"],
  peopleOff: ["Отключить рекомендации", "Ұсыныстарды өшіру", "Turn off suggestions"],
  peopleAbout: ["Выбери школу и специальности КБТУ, которые тебе интересны.", "ҚБТУ мектебін және өзіңе қызықты мамандықтарды таңда.", "Choose a KBTU school and the programmes that interest you."],
  peopleConsent: ["Студенты, включившие рекомендации, могут увидеть твоё краткое имя, фото, школу и курс. Сначала показываем совпадения по специальностям. Если их мало, добавляем студентов из той же школы. Из твоих специальностей видны только общие.", "Ұсыныстарды қосқан студенттер қысқа атыңды, суретіңді, мектебіңді және курсыңды көре алады. Алдымен ортақ мамандықтар бойынша сәйкестіктерді көрсетеміз. Олар аз болса, сол мектептің студенттерін қосамыз. Мамандықтарыңның тек ортақтары көрінеді.", "Students who opt in can see your short name, photo, school and year. We show shared programme matches first and add students from the same school when there are few matches. Only the programmes you share are shown."],
  peopleUnavailable: ["Подтверди аккаунт КБТУ и разреши запросы в друзья, чтобы видеть рекомендации.", "Ұсыныстарды көру үшін ҚБТУ аккаунтыңды раста және достық сұрауларына рұқсат бер.", "Verify your KBTU account and allow friend requests to see suggestions."],
  peopleEmpty: ["Пока нет совпадений по этим специальностям", "Бұл мамандықтар бойынша әзірге сәйкестік жоқ", "No matches for these programmes yet"],
  allPeople: ["Все", "Барлығы", "All"],
  fromYourSchool: ["Из твоей школы", "Сенің мектебіңнен", "From your school"],
} as const;
const index = { ru: 0, kk: 1, en: 2 } as const;

export const cw = (key: keyof typeof words): string => words[key][index[i18n.lang]];

// Common CV languages, shown in the app's language and searchable in all three.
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

export const CV_POPULAR_LANGUAGES = ['kk', 'ru', 'en'] as const;
export const CV_LANGUAGE_CODES = Object.keys(languages) as (keyof typeof languages)[];
export const CV_LEVELS = ['A1', 'A2', 'B1', 'B2', 'C1', 'C2'] as const;
export const cvLevelName = (level: string): string => level === 'native' ? cw('native') : level;

export function cvLanguageName(code: string): string {
  return Object.prototype.hasOwnProperty.call(languages, code) ? languages[code as keyof typeof languages][index[i18n.lang]] : code;
}

export function matchingCvLanguages(query: string) {
  const search = query.trim().toLowerCase();
  return CV_LANGUAGE_CODES.filter((code) => code === search || languages[code].some((name) => name.toLowerCase().includes(search)))
    .sort((a, b) => cvLanguageName(a).localeCompare(cvLanguageName(b), i18n.lang));
}
