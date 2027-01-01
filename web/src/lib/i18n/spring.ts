// The spring timetable builder's words (screens/spring), in their own chunk: out of the start bundle. Russian keeps
// clear of gendered verbs. {n}: a count; the other braces are named where they are used.
import { i18n, show } from './index.svelte';
import type { Plural } from './ru';

const p = (one: string, few: string, many: string): Plural => ({ one, few, many, other: few });
const en = (one: string, other: string): Plural => ({ one, other });

const lines = [
  ["cap", "Весна", "Көктем", "Spring"],
  ["capGroups", "Потоки", "Ағындар", "Streams"],
  ["capSubjects", "Предметы", "Пәндер", "Subjects"],
  ["capNew", "Поток", "Ағын", "Stream"],

  // the first use: the feature's own consent, before anything is stored
  ["cHead", "Соберём весеннюю неделю", "Көктемгі аптаны құрайық", "Let's build your spring week"],
  // (the screen's lines say what the policy's section 19 says, shorter: change them together)
  ["c1", "Предметы, основную и запасную недели другие студенты не видят. Связь с аккаунтом и даты видят операторы.", "Пәндеріңді, негізгі және қосалқы апталарыңды басқа студенттер көрмейді. Аккаунтпен байланысын және күндерін операторлар көреді.", "Other students never see your subjects, main or spare week. Operators can see the link to your account and the dates."],
  ["c2", "Поток, который ты добавишь, увидят все студенты, без твоего имени.", "Өзің қосқан ағынды барлық студент көреді, атың көрсетілмейді.", "A stream you add is seen by all students, without your name."],
  ["c3", "15 июля потоки, недели и жалобы стираются. Удалишь аккаунт раньше: сотрётся твоё, а добавленные потоки останутся без связи с тобой. Согласие хранится до удаления аккаунта.", "15 шілдеде ағындар, апталар және шағымдар өшіріледі. Аккаунтты ертерек жойсаң, өз деректерің өшеді, ал қосқан ағындарың сенімен байланыссыз қалады. Келісім аккаунт жойылғанша сақталады.", "On July 15 streams, weeks and reports are erased. Delete your account sooner and your own records go, while streams you added stay, no longer linked to you. This consent is kept until the account is deleted."],
  ["c4", "Неделя, которую ты применишь, станет твоим расписанием, и помощник будет её учитывать.", "Қолданған аптаң сабақ кестеңе айналады, көмекші оны ескереді.", "A week you apply becomes your timetable, and the assistant uses it."],
  ["cOk", "Согласиться и начать", "Келісіп, бастау", "Agree and start"],

  // subjects
  ["subjects", "Предметы", "Пәндер", "Subjects"],
  ["add", "Добавить предмет", "Пән қосу", "Add a subject"],
  ["find", "Название или код", "Атауы немесе коды", "Name or code"],
  ["max", "Не больше восьми предметов", "Сегіз пәннен артық емес", "Eight subjects at most"],
  ["drop", "Убрать предмет", "Пәнді алып тастау", "Remove the subject"],
  ["empty", "Назови предметы, и недели без накладок соберутся сами", "Пәндеріңді ата, қабаттаспайтын апталар өзі құралады", "Name your subjects and the weeks without clashes come together"],
  ["nGroups", p("{n} поток", "{n} потока", "{n} потоков"), "{n} ағын", en("{n} stream", "{n} streams")],
  ["noGroups", "Потоков пока нет", "Ағындар әзірге жоқ", "No streams yet"],
  ["nothing", "Ничего не нашлось", "Ештеңе табылмады", "Nothing found"],

  // a subject's streams ("group" is said only of language courses)
  ["group", "Поток {g}", "{g} ағыны", "Stream {g}"],
  ["uni", "От университета", "Университеттен", "From the university"],
  ["stu", "От студента", "Студенттен", "From a student"],
  ["useNote", "Сними галочку, и поток не попадёт в недели", "Белгіні алсаң, ағын апталарға кірмейді", "Untick a stream and the weeks leave it out"],
  ["wrong", "Здесь ошибка", "Мұнда қате бар", "This is wrong"],
  ["wrongAsk", "Сообщить об ошибке?", "Қате туралы хабарлау керек пе?", "Report a mistake?"],
  ["wrongText", "Поток уйдёт из твоих недель. Если так скажут трое, его скроют у всех.", "Ағын апталарыңнан алынады. Үш студент осылай айтса, ол бәрінен жасырылады.", "The stream leaves your weeks. When three students say so, it is hidden for everyone."],
  ["wrongOk", "Сообщить", "Хабарлау", "Report"],
  ["wrongDone", "Спасибо, потока больше нет в твоих неделях", "Рақмет, ағын апталарыңнан алынды", "Thanks, the stream has left your weeks"],
  ["addGroup", "Добавить поток", "Ағын қосу", "Add a stream"],
  ["forum", "Предмет на Форуме", "Пән Форумда", "The subject in the Forum"],

  // a stream added by hand
  ["label", "Номер потока", "Ағын нөмірі", "Stream number"],
  ["day", "День", "Күн", "Day"],
  ["begins", "Начало", "Басталуы", "Starts"],
  ["ends", "Конец", "Аяқталуы", "Ends"],
  ["room", "Аудитория", "Аудитория", "Room"],
  ["kind", "Вид занятия", "Сабақ түрі", "Kind of class"],
  ["another", "Ещё занятие", "Тағы бір сабақ", "Another class"],
  ["unclass", "Убрать занятие", "Сабақты алып тастау", "Remove the class"],
  ["kLecture", "Лекция", "Дәріс", "Lecture"],
  ["kPractice", "Практика", "Практика", "Practice"],
  ["kLab", "Лаб.", "Зертхана", "Lab"],
  ["addNote", "Поток увидят все студенты, без твоего имени. Преподавателя не указываем.", "Ағынды барлық студент көреді, атың көрсетілмейді. Оқытушы жазылмайды.", "All students will see the stream, without your name. No teacher is written."],
  ["addOk", "Добавить", "Қосу", "Add"],
  ["addBad", "Проверь время: 09:00, начало раньше конца", "Уақытты тексер: 09:00, басталуы аяқталуынан ерте", "Check the time: like 09:00, starting before it ends"],
  ["addBadLabel", "Номер потока: цифры и латинские буквы, например 01 или 2-1", "Ағын нөмірі: сандар мен латын әріптері, мысалы 01 не 2-1", "Stream number: digits and Latin letters, like 01 or 2-1"],
  ["addBadRoom", "Аудитория: например 305, 1-12 или online", "Аудитория: мысалы 305, 1-12 не online", "Room: like 305, 1-12 or online"],
  ["addClash", "Два занятия потока идут в одно время", "Ағынның екі сабағы бір уақытта өтеді", "Two of the stream's classes meet at the same time"],

  // the weeks that fit
  ["fit", "Подходящие недели", "Сәйкес апталар", "Weeks that fit"],
  ["of", "{i} из {n}", "{n} ішінен {i}", "{i} of {n}"],
  ["first", "Показаны первые {n}. Сними галочки с лишних потоков, и останутся нужные.", "Алғашқы {n} көрсетілді. Артық ағындардан белгіні алсаң, керектері қалады.", "The first {n} are shown. Untick the streams you do not want and the right ones stay."],
  ["main", "Основная", "Негізгі", "Main"],
  ["spare", "Запасная", "Қосалқы", "Spare"],
  ["keepMain", "Сделать основной", "Негізгі ету", "Keep as main"],
  ["keepSpare", "В запасные", "Қосалқыға алу", "Keep as spare"],
  ["spareHint", "Запасная пригодится, если потоки заполнятся", "Ағындар толып қалса, қосалқы апта керек болады", "A spare helps if the streams fill up"],
  ["none", "Без накладок не выходит", "Қабаттаспай құралмайды", "No week without a clash"],
  ["always", "{a} и {b} идут в одно время во всех потоках", "{a} мен {b} барлық ағында бір уақытта өтеді", "{a} and {b} meet at the same time in every stream"],
  ["some", "{a} и {b} пересекаются в части потоков", "{a} мен {b} кейбір ағында қабаттасады", "{a} and {b} clash in some of their streams"],
  ["missing", "{a}: потоков пока нет", "{a}: ағындар әзірге жоқ", "{a}: no streams yet"],
  ["allOff", "{a}: со всех потоков снята галочка", "{a}: барлық ағыннан белгі алынған", "{a}: every stream is unticked"],
  ["fix", "Убери один из предметов или добавь поток, которого здесь нет", "Пәндердің бірін алып таста не мұнда жоқ ағынды қос", "Remove one of the subjects or add a stream that is missing here"],
  ["limit", "Слишком много сочетаний. Сними галочки с лишних потоков.", "Тым көп үйлесім. Артық ағындардан белгіні ал.", "Too many combinations. Untick the streams you do not want."],
  ["many", "{a}: больше 12 потоков, оставь нужные", "{a}: 12-ден көп ағын бар, керегін қалдыр", "{a}: more than 12 streams, keep the ones you want"],
  ["gone", "{a}: этого потока больше нет. Выбери неделю заново.", "{a}: бұл ағын енді жоқ. Аптаны қайта таңда.", "{a}: this stream is gone. Pick the week again."],
  ["days", p("{n} день", "{n} дня", "{n} дней"), "{n} күн", en("{n} day", "{n} days")],
  ["free", "{d} без пар", "{d} сабақсыз", "{d} free"],
  ["gaps", p("{n} окно", "{n} окна", "{n} окон"), "{n} үзіліс", en("{n} gap", "{n} gaps")],
  ["noGaps", "без окон", "үзіліссіз", "no gaps"],

  // my timetable, and a friend
  ["apply", "Сделать моим расписанием", "Менің кестем ету", "Make it my timetable"],
  ["from", "Станет твоим расписанием с {date}", "{date} бастап сенің кестең бола алады", "It can become your timetable from {date}"],
  ["applyAsk", "Заменить расписание?", "Кестені ауыстыру керек пе?", "Replace your timetable?"],
  ["applyText", "Неделя, которая сейчас в приложении, сотрётся целиком. На её место встанет основная.", "Қазір қолданбадағы апта толық өшіріледі. Орнына негізгі апта қойылады.", "The week now in the app is erased whole. The main one takes its place."],
  ["applyOk", "Заменить", "Ауыстыру", "Replace"],
  ["applied", "Это теперь твоё расписание", "Бұл енді сенің кестең", "This is your timetable now"],
  ["send", "Отправить другу", "Досқа жіберу", "Send to a friend"],
  ["start", "Начать с этих предметов", "Осы пәндерден бастау", "Start from these subjects"],
  ["startNote", "Предметы те же, потоки выберешь свои", "Пәндер сол, ағындарды өзің таңдайсың", "The same subjects, the streams are yours to pick"],
  ["failed", "Не сохранилось. Попробуй ещё раз.", "Сақталмады. Қайталап көр.", "Not saved. Try again."],
  ["ownStream", "Это твой поток: просто сними с него галочку", "Бұл өз ағының: белгісін алып таста", "This stream is yours: just untick it"],
  ["termOver", "Весенний семестр уже закончился", "Көктемгі семестр аяқталды", "The spring term is over"],
  ["friendWeek", "Неделя друга", "Досыңның аптасы", "A friend's week"],
  ["sendText", "Моя весенняя неделя в KBTU App", "KBTU App-тағы көктемгі аптам", "My spring week in KBTU App"],
  ["entry", "Собрать весеннюю неделю", "Көктемгі аптаны құрау", "Build your spring week"],
  ["closed", "Весеннюю неделю можно собрать с 1 ноября", "Көктемгі аптаны 1 қарашадан бастап құруға болады", "The spring week opens on November 1"],
  ["quotaAdd", "На сегодня хватит: три новых потока по предмету в сутки", "Бүгінге жетеді: тәулігіне бір пәнге үш жаңа ағын", "That is enough for today: three new streams per subject a day"],
  ["quotaWrong", "На сегодня хватит сообщений об ошибках", "Бүгінге қате туралы хабарлар жетеді", "That is enough mistake reports for today"],
  ["signIn", "Это для студентов, подтвердивших вход через университет", "Бұл университет арқылы кірген студенттерге арналған", "This is for students signed in through the university"],
  ["policy", "Сначала прими новые правила приложения", "Алдымен қолданбаның жаңа ережелерін қабылда", "Accept the app's new rules first"],
  ["agreeFirst", "Сначала согласись с условиями весенней недели", "Алдымен көктемгі апта шарттарына келіс", "Agree to the spring week's terms first"],
  ["hiddenStream", "Этот поток скрыт: о нём сообщили как об ошибке", "Бұл ағын жасырылған: ол қате деп хабарланған", "This stream is hidden: it was reported as wrong"],
  ["merged", "Неделя менялась на другом устройстве, всё сведено вместе", "Апта басқа құрылғыда өзгерген, бәрі біріктірілді", "The week changed on another device, both are kept"],
  ["changed", "Потоки изменились, проверь основную неделю", "Ағындар өзгерді, негізгі аптаны тексер", "The streams changed, check your main week"],
  ["notYet", "Ещё рано: весенний семестр пока не начался", "Әлі ерте: көктемгі семестр басталған жоқ", "Too early: the spring term has not begun"],
  ["friendGone", "Потоков из этой ссылки больше нет", "Бұл сілтемедегі ағындар енді жоқ", "The streams in this link are gone"],
] as const;
const words = Object.fromEntries(lines.map(([key, ru, kk, en]) => [key, { ru, kk, en }])) as Record<string, Record<'ru' | 'kk' | 'en', string | Plural>>;
export type SpringWord = typeof lines[number][0];
/** a word; n: counted by the language's own rules */
export const sw = (key: SpringWord, vars?: Record<string, string | number>, n?: number): string => show(words[key][i18n.lang], n, vars);
