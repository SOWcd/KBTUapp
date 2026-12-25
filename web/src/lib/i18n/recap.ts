// The semester recap's words (lib/recap.ts, screens/recap), in their own chunk as mafia.ts's are. Each fact has two or
// three lines of its own, so two friends rarely read the same. By the timetable only: never "you attended". Russian
// keeps clear of gendered verbs. {n}: the fact's number.
import { i18n, show, type Lang } from './index.svelte';
import type { Plural } from './ru';

type Line = string | Plural;
const p = (one: string, few: string, many: string): Plural => ({ one, few, many, other: few });
const en = (one: string, other: string): Plural => ({ one, other });

export const FACTS = {
  no: { // which student of the app I am, by order of joining
    ru: ['Твой номер в KBTU App: {n}. Место в истории занято', 'Студент № {n} в KBTU App. Звучит почти как позывной', '№ {n} по порядку входа. Хоть на футболку печатай'],
    kk: ['KBTU App-тағы нөмірің: {n}. Тарихтан орын алынды', 'KBTU App-тағы № {n} студент. Құпия агенттің аты сияқты', 'Кіру реті бойынша № {n}. Футболкаға басып шығаруға болады'],
    en: ['Your number in KBTU App: {n}. A place in history, taken', 'KBTU App student No. {n}. Sounds like a call sign', 'No. {n} to join. Worth printing on a T-shirt'],
  },
  classes: { // {h} hours
    ru: [p('{n} пара в расписании, это {h} ч. Пора пускать титры', '{n} пары в расписании, это {h} ч. Пора пускать титры', '{n} пар в расписании, это {h} ч. Пора пускать титры'),
      p('Семестр в цифрах: {n} пара, {h} ч. Будильник просит отпуск', 'Семестр в цифрах: {n} пары, {h} ч. Будильник просит отпуск', 'Семестр в цифрах: {n} пар, {h} ч. Будильник просит отпуск'),
      'Пар по расписанию: {n}. Часов: {h}. Перерывов на кофе: мало'],
    kk: ['Кестеде {n} сабақ, бұл {h} сағат. Титр шығаратын уақыт келді', 'Семестр сандармен: {n} сабақ, {h} сағат. Оятқыш демалыс сұрап тұр', 'Кесте бойынша сабақ: {n}. Сағат: {h}. Кофеге үзіліс: аз'],
    en: [en('{n} class on the timetable, {h} h. Roll the end credits', '{n} classes on the timetable, {h} h. Roll the end credits'),
      en('The semester in numbers: {n} class, {h} h. The alarm clock wants a holiday', 'The semester in numbers: {n} classes, {h} h. The alarm clock wants a holiday'),
      'Classes on the timetable: {n}. Hours: {h}. Coffee breaks: not enough'],
  },
  day: { // the heaviest weekday {day}, {n} classes
    ru: ['Самый тяжёлый день: {day}. Пар: {n}. Кофе: без счёта', p('Главный босс недели: {day}, {n} пара', 'Главный босс недели: {day}, {n} пары', 'Главный босс недели: {day}, {n} пар')],
    kk: ['Ең ауыр күн: {day}. Сабақ: {n}. Кофе: есепсіз', 'Аптаның басты боссы: {day}, {n} сабақ'],
    en: ['Heaviest day: {day}. Classes: {n}. Coffees: nobody counted', en('Final boss of the week: {day}, {n} class', 'Final boss of the week: {day}, {n} classes')],
  },
  room: { // {room}, {n} hours
    ru: ['Твой второй дом: {room}. По расписанию там {n} ч', '{room}: {n} ч по расписанию. Пора платить за аренду', 'Больше всего часов в расписании у {room}: {n}. Стул уже помнит тебя'],
    kk: ['Екінші үйің: {room}. Кесте бойынша онда {n} сағат', '{room}: кесте бойынша {n} сағат. Жалдау ақысын төлейтін уақыт келді', 'Кестеде ең көп сағат {room} үлесінде: {n}. Орындық сені танып қалды'],
    en: ['Your second home: {room}. {n} h there on the timetable', '{room}: {n} h on the timetable. Time to pay rent', 'Most hours on your timetable go to {room}: {n}. The chair knows you by now'],
  },
  early: { // {time}, {n} mornings
    ru: ['Самый ранний старт: {time}. Таких утр: {n}. Кровать всё помнит', p('Пара в {time}. И так {n} раз за семестр. Уважение', 'Пара в {time}. И так {n} раза за семестр. Уважение', 'Пара в {time}. И так {n} раз за семестр. Уважение')],
    kk: ['Ең ерте басталу: {time}. Ондай таңдар: {n}. Төсек бәрін есінде сақтайды', 'Сабақ басталуы: {time}. Семестрде {n} рет осылай. Құрмет'],
    en: ['Earliest start: {time}. Mornings like that: {n}. Your bed remembers', en('Class at {time}. {n} time this semester. Respect', 'Class at {time}. {n} times this semester. Respect')],
  },
  clubs: {
    ru: ['Клубов: {n}. Свободных вечеров: меньше', p('{n} клуб считает тебя своим человеком', '{n} клуба считают тебя своим человеком', '{n} клубов считают тебя своим человеком')],
    kk: ['Клуб саны: {n}. Бос кештер: азырақ', '{n} клуб сені өз адамым деп санайды'],
    en: ['Clubs: {n}. Free evenings: fewer', en('{n} club calls you one of their own', '{n} clubs call you one of their own')],
  },
  events: {
    ru: ['Событий, до которых дошли ноги: {n}. Не «может, приду», а правда на месте', p('{n} событие с твоей отметкой на входе. Диван проиграл', '{n} события с твоей отметкой на входе. Диван проиграл', '{n} событий с твоей отметкой на входе. Диван проиграл')],
    kk: ['Шынымен барған іс-шараң: {n}. «Мүмкін барармын» емес', 'Кіреберісте белгің бар іс-шара: {n}. Диван жеңілді'],
    en: ['Events you actually got to: {n}. Not a "maybe" in sight', en('{n} event with your check-in at the door. The sofa lost', '{n} events with your check-in at the door. The sofa lost')],
  },
  friends: {
    ru: ['Друзей в приложении: {n}. Есть кому занять место в столовой', p('{n} друг в приложении. Есть с кем делить дедлайны', '{n} друга в приложении. Есть с кем делить дедлайны', '{n} друзей в приложении. Есть с кем делить дедлайны')],
    kk: ['Қосымшадағы достарың: {n}. Асханада орын алып қоятын адам бар', 'Қосымшада {n} дос. Дедлайнды бөлісетін адам бар'],
    en: ['Friends in the app: {n}. Someone will save you a seat in the canteen', en('{n} friend in the app. Someone to share deadlines with', '{n} friends in the app. Plenty to share deadlines with')],
  },
  days: { // of the last 30
    ru: ['Дней в приложении за последний месяц: {n}. Нам приятно', '{n} из 30 последних дней с KBTU App. Это уже отношения'],
    kk: ['Соңғы айда қосымшада болған күндерің: {n}. Бізге жағымды', 'Соңғы 30 күннің {n} күні KBTU App-пен. Бұл енді қарым-қатынас'],
    en: ['Days in the app over the last month: {n}. We are flattered', '{n} of the last 30 days with KBTU App. This is getting serious'],
  },
  chess: {
    ru: ['Партий в шахматы: {n}. Ферзь знает тебя в лицо', 'Шахматных партий: {n}. Перемена прошла не зря'],
    kk: ['Шахмат партиясы: {n}. Уәзір сені таниды', 'Ойналған шахмат: {n}. Үзіліс босқа кетпеді'],
    en: ['Chess games: {n}. The queen knows your face', 'Games of chess: {n}. Breaks well spent'],
  },
  chessWins: { // {n} wins of {games}
    ru: ['Побед в шахматах: {n} из {games}. Гроссмейстеры напряглись', 'Партий в шахматы: {games}, побед: {n}. Соперники запомнили'],
    kk: ['Шахматтағы жеңіс: {games} партиядан {n}. Гроссмейстерлер алаңдай бастады', 'Шахмат партиясы: {games}, жеңіс: {n}. Қарсыластар есте сақтады'],
    en: ['Chess wins: {n} of {games}. Grandmasters are getting nervous', 'Chess games: {games}, wins: {n}. Your rivals remember'],
  },
  posts: { // under my own name only
    ru: ['Постов на Форуме под своим именем: {n}. Смело', 'Форум знает тебя по имени. Постов: {n}'],
    kk: ['Форумда өз атыңмен жазған посттар: {n}. Батыл', 'Форум сені атыңмен біледі. Пост саны: {n}'],
    en: ['Forum posts under your own name: {n}. Bold', 'The Forum knows you by name. Posts: {n}'],
  },
  'all.students': {
    ru: ['Студентов в KBTU App: {n}. В один лифт уже не влезем', p('Нас {n} студент в KBTU App', 'Нас {n} студента в KBTU App. Почти свой город', 'Нас {n} студентов в KBTU App. Почти свой город')],
    kk: ['KBTU App-тағы студенттер: {n}. Бір лифтке сыймаймыз', 'KBTU App-та біз {n} студентпіз. Өз қаламыз десе де болады'],
    en: ['Students in KBTU App: {n}. We no longer fit in one lift', en('{n} student in KBTU App', '{n} of us in KBTU App. Nearly a town of our own')],
  },
  'all.checkins': {
    ru: ['Отметок на входе событий: {n}. Сканеры просят каникулы', p('{n} раз кто-то из нас пришёл на событие, а не остался дома', '{n} раза кто-то из нас пришёл на событие, а не остался дома', '{n} раз кто-то из нас пришёл на событие, а не остался дома')],
    kk: ['Іс-шара кіреберісіндегі белгілер: {n}. Сканерлер каникул сұрап тұр', 'Біз үйде қалмай, іс-шараға {n} рет бардық'],
    en: ['Check-ins at event doors: {n}. The scanners want a holiday', en('{n} time one of us went out instead of staying in', '{n} times one of us went out instead of staying in')],
  },
  'all.friendships': {
    ru: ['Пар друзей в приложении: {n}. Кампус теснее, чем кажется', 'Дружб в KBTU App: {n}. И это только те, что с кнопкой'],
    kk: ['Қосымшадағы дос жұптар: {n}. Кампус ойлағаннан да тар', 'KBTU App-тағы достық: {n}. Бұл тек батырма басылғандары'],
    en: ['Pairs of friends in the app: {n}. The campus is smaller than it looks', 'Friendships in KBTU App: {n}. And those are only the ones with a button'],
  },
  'all.memberships': {
    ru: ['Мест в клубах занято: {n}. Скучать вместе веселее', 'Клубы собрали участников: {n}. После пар жизнь только начинается'],
    kk: ['Клубтарда алынған орын: {n}. Бірге зеріккен де көңілді', 'Клубтар жинаған мүшелер: {n}. Сабақтан кейін өмір енді басталады'],
    en: ['Club places taken: {n}. Even boredom is better together', 'Club memberships: {n}. Life starts after class'],
  },
  'all.posts': {
    ru: ['Постов на Форуме под своими именами: {n}. Молчать не вышло', 'Столько раз на Форуме подписались своим именем: {n}'],
    kk: ['Форумда өз атымен жазылған посттар: {n}. Үндемей қала алмадық', 'Форумда өз атымен қол қойылған: {n} рет'],
    en: ['Forum posts under real names: {n}. Staying quiet did not work out', 'Times someone signed a Forum post with their own name: {n}'],
  },
  'all.events': {
    ru: ['Событий, на которые мы пришли: {n}. Календарь не скучал', p('{n} событие за плечами. Кто-то всё это организовал, спасибо им', '{n} события за плечами. Кто-то всё это организовал, спасибо им', '{n} событий за плечами. Кто-то всё это организовал, спасибо им')],
    kk: ['Біз барған іс-шаралар: {n}. Күнтізбе зерікпеді', 'Артта {n} іс-шара қалды. Ұйымдастырғандарға рақмет'],
    en: ['Events we turned up to: {n}. The calendar was never bored', en('{n} event behind us. Someone organised it, thank them', '{n} events behind us. Someone organised every one, thank them')],
  },
} satisfies Record<string, Record<Lang, Line[]>>;
export type Fact = keyof typeof FACTS;

/** a fact's line for this person: seed picks the variant */
export function factLine(key: Fact, seed: number, n: number, vars?: Record<string, string | number>): string {
  const all: Line[] = FACTS[key][i18n.lang];
  return show(all[seed % all.length], n, vars);
}

const lines = [
  ["title", "Итоги", "Қорытынды", "Recap"],
  ["mine", "Твой семестр", "Сенің семестрің", "Your semester"],
  ["campus", "Наш семестр", "Біздің семестр", "Our semester"],
  ["next", "Дальше", "Келесі", "Next"],
  ["prev", "Назад", "Артқа", "Back"],
  ["again", "Ещё раз", "Тағы бір рет", "Once more"],
  ["guest", "У тебя тоже есть своя история. Войди через KBTU, и посчитаем", "Сенің де өз хикаяң бар. KBTU арқылы кір, бірге санаймыз", "You have a story of your own. Sign in with KBTU and we'll count it up"],
  ["signIn", "Войти через KBTU", "KBTU арқылы кіру", "Sign in with KBTU"],
  ["story", "В историю", "Сториске", "To my story"],
  ["send", "Отправить", "Жіберу", "Send"],
  ["save", "Сохранить", "Сақтау", "Save"],
] as const;
const words = Object.fromEntries(lines.map(([key, ru, kk, en]) => [key, { ru, kk, en }]));
export const rw = (key: typeof lines[number][0]): string => show(words[key][i18n.lang]);
