// The spring timetable builder's words (screens/spring), in their own chunk: out of the start bundle. Russian keeps
// clear of gendered verbs. {n}: a count; the other braces are named where they are used.
import { i18n, show } from './index.svelte';
import type { Plural } from './ru';

const p = (one: string, few: string, many: string): Plural => ({ one, few, many, other: few });
const en = (one: string, other: string): Plural => ({ one, other });

const lines = [
  ["cap", "Весна", "Көктем", "Spring"],
  ["capGroups", "Группы", "Топтар", "Groups"],
  ["capSubjects", "Предметы", "Пәндер", "Subjects"],
  ["capNew", "Новая группа", "Жаңа топ", "New group"],
  ["capWeek", "Неделя", "Апта", "Week"],

  // the first use: the feature's own consent, before anything is stored
  ["cHead", "Соберём весеннюю неделю", "Көктемгі аптаны құрайық", "Let's build your spring week"],
  ["c1", "Твои предметы, основная и запасная недели хранятся только для тебя.", "Пәндерің, негізгі және қосалқы апталарың тек өзің үшін сақталады.", "Your subjects, main and spare weeks are kept for you alone."],
  ["c2", "Группу, которую ты добавишь, увидят все студенты, без твоего имени.", "Өзің қосқан топты барлық студент көреді, атың көрсетілмейді.", "A group you add is seen by all students, without your name."],
  ["c3", "Всё стирается 15 июля или вместе с аккаунтом.", "Бәрі 15 шілдеде немесе аккаунтпен бірге өшіріледі.", "Everything is erased on July 15 or with your account."],
  ["cOk", "Согласиться и начать", "Келісіп, бастау", "Agree and start"],
  ["cMore", "Правила целиком", "Толық ережелер", "The full rules"],

  // subjects
  ["subjects", "Предметы", "Пәндер", "Subjects"],
  ["add", "Добавить предмет", "Пән қосу", "Add a subject"],
  ["find", "Название или код", "Атауы немесе коды", "Name or code"],
  ["max", "Не больше восьми предметов", "Сегіз пәннен артық емес", "Eight subjects at most"],
  ["drop", "Убрать предмет", "Пәнді алып тастау", "Remove the subject"],
  ["empty", "Назови предметы, и недели без накладок соберутся сами", "Пәндеріңді ата, қабаттаспайтын апталар өзі құралады", "Name your subjects and the weeks without clashes come together"],
  ["nGroups", p("{n} группа", "{n} группы", "{n} групп"), "{n} топ", en("{n} group", "{n} groups")],
  ["noGroups", "Групп пока нет", "Топтар әзірге жоқ", "No groups yet"],
  ["nothing", "Ничего не нашлось", "Ештеңе табылмады", "Nothing found"],

  // a subject's groups
  ["group", "Группа {g}", "{g} тобы", "Group {g}"],
  ["uni", "От университета", "Университеттен", "From the university"],
  ["stu", "От студента", "Студенттен", "From a student"],
  ["useNote", "Сними галочку, и группа не попадёт в недели", "Белгіні алсаң, топ апталарға кірмейді", "Untick a group and the weeks leave it out"],
  ["wrong", "Здесь ошибка", "Мұнда қате бар", "This is wrong"],
  ["wrongAsk", "Сообщить об ошибке?", "Қате туралы хабарлау керек пе?", "Report a mistake?"],
  ["wrongText", "Группа уйдёт из твоих недель. Если так скажут трое, её скроют у всех.", "Топ апталарыңнан алынады. Үш студент осылай айтса, ол бәрінен жасырылады.", "The group leaves your weeks. When three students say so, it is hidden for everyone."],
  ["wrongOk", "Сообщить", "Хабарлау", "Report"],
  ["wrongDone", "Спасибо, группы больше нет в твоих неделях", "Рақмет, топ апталарыңнан алынды", "Thanks, the group has left your weeks"],
  ["addGroup", "Добавить группу", "Топ қосу", "Add a group"],
  ["forum", "Форум о предмете", "Форум пән туралы", "The Forum on this subject"],
  ["reviews", "Отзывы", "Пікірлер", "Reviews"],
  ["ask", "Спросить на Форуме", "Форумда сұрау", "Ask in the Forum"],

  // a group added by hand
  ["label", "Номер группы", "Топ нөмірі", "Group number"],
  ["day", "День", "Күн", "Day"],
  ["begins", "Начало", "Басталуы", "Starts"],
  ["ends", "Конец", "Аяқталуы", "Ends"],
  ["room", "Аудитория", "Аудитория", "Room"],
  ["kind", "Вид занятия", "Сабақ түрі", "Kind of class"],
  ["another", "Ещё занятие", "Тағы бір сабақ", "Another class"],
  ["addNote", "Группу увидят все студенты, без твоего имени. Преподавателя не указываем.", "Топты барлық студент көреді, атың көрсетілмейді. Оқытушы жазылмайды.", "All students will see the group, without your name. No teacher is written."],
  ["addOk", "Добавить", "Қосу", "Add"],
  ["addBad", "Проверь время: 09:00, начало раньше конца", "Уақытты тексер: 09:00, басталуы аяқталуынан ерте", "Check the time: like 09:00, starting before it ends"],

  // the weeks that fit
  ["fit", "Подходящие недели", "Сәйкес апталар", "Weeks that fit"],
  ["of", "{i} из {n}", "{n} ішінен {i}", "{i} of {n}"],
  ["first", "Показаны первые {n}. Сними галочки с лишних групп, и останутся нужные.", "Алғашқы {n} көрсетілді. Артық топтардан белгіні алсаң, керектері қалады.", "The first {n} are shown. Untick the groups you do not want and the right ones stay."],
  ["main", "Основная", "Негізгі", "Main"],
  ["spare", "Запасная", "Қосалқы", "Spare"],
  ["keepMain", "Сделать основной", "Негізгі ету", "Keep as main"],
  ["keepSpare", "В запасные", "Қосалқыға алу", "Keep as spare"],
  ["spareHint", "Запасная пригодится, если группы заполнятся", "Топтар толып қалса, қосалқы апта керек болады", "A spare helps if the groups fill up"],
  ["noMain", "Основной недели пока нет", "Негізгі апта әзірге жоқ", "No main week yet"],
  ["noSpare", "Запасной пока нет", "Қосалқы апта әзірге жоқ", "No spare week yet"],
  ["none", "Без накладок не выходит", "Қабаттаспай құралмайды", "No week without a clash"],
  ["always", "{a} и {b} идут в одно время во всех группах", "{a} мен {b} барлық топта бір уақытта өтеді", "{a} and {b} meet at the same time in every group"],
  ["some", "{a} и {b} пересекаются в части групп", "{a} мен {b} кейбір топта қабаттасады", "{a} and {b} clash in some of their groups"],
  ["missing", "{a}: групп пока нет", "{a}: топтар әзірге жоқ", "{a}: no groups yet"],
  ["fix", "Убери один из предметов или добавь группу, которой здесь нет", "Пәндердің бірін алып таста не мұнда жоқ топты қос", "Remove one of the subjects or add a group that is missing here"],
  ["limit", "Слишком много сочетаний. Сними галочки с лишних групп.", "Тым көп үйлесім. Артық топтардан белгіні ал.", "Too many combinations. Untick the groups you do not want."],
  ["many", "{a}: больше 12 групп, оставь нужные", "{a}: 12-ден көп топ бар, керегін қалдыр", "{a}: more than 12 groups, keep the ones you want"],
  ["gone", "{a}: этой группы больше нет. Выбери неделю заново.", "{a}: бұл топ енді жоқ. Аптаны қайта таңда.", "{a}: this group is gone. Pick the week again."],
  ["days", p("{n} день", "{n} дня", "{n} дней"), "{n} күн", en("{n} day", "{n} days")],
  ["free", "{d} без пар", "{d} сабақсыз", "{d} free"],
  ["gaps", p("{n} окно", "{n} окна", "{n} окон"), "{n} үзіліс", en("{n} gap", "{n} gaps")],
  ["noGaps", "без окон", "үзіліссіз", "no gaps"],
  ["fewDays", "Меньше дней", "Күні аз", "Fewest days"],
  ["late", "Позже начало", "Кеш басталады", "Latest start"],
  ["early", "Раньше конец", "Ерте бітеді", "Earliest end"],

  // my timetable, and a friend
  ["apply", "Сделать моим расписанием", "Менің кестем ету", "Make it my timetable"],
  ["from", "Станет твоим расписанием с {date}", "{date} бастап сенің кестең бола алады", "It can become your timetable from {date}"],
  ["applyAsk", "Заменить расписание?", "Кестені ауыстыру керек пе?", "Replace your timetable?"],
  ["applyText", "Неделя, которая сейчас в приложении, сотрётся целиком. На её место встанет основная.", "Қазір қолданбадағы апта толық өшіріледі. Орнына негізгі апта қойылады.", "The week now in the app is erased whole. The main one takes its place."],
  ["applyOk", "Заменить", "Ауыстыру", "Replace"],
  ["applied", "Это теперь твоё расписание", "Бұл енді сенің кестең", "This is your timetable now"],
  ["send", "Отправить другу", "Досқа жіберу", "Send to a friend"],
  ["sharedBy", "Неделя от {name}", "{name} жіберген апта", "A week from {name}"],
  ["start", "Начать с этих предметов", "Осы пәндерден бастау", "Start from these subjects"],
  ["startNote", "Предметы те же, группы выберешь свои", "Пәндер сол, топтарды өзің таңдайсың", "The same subjects, the groups are yours to pick"],
  ["failed", "Не сохранилось. Попробуй ещё раз.", "Сақталмады. Қайталап көр.", "Not saved. Try again."],
] as const;
const words = Object.fromEntries(lines.map(([key, ru, kk, en]) => [key, { ru, kk, en }])) as Record<string, Record<'ru' | 'kk' | 'en', string | Plural>>;
export type SpringWord = typeof lines[number][0];
/** a word; n: counted by the language's own rules */
export const sw = (key: SpringWord, vars?: Record<string, string | number>, n?: number): string => show(words[key][i18n.lang], n, vars);
