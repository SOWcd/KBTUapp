// The birthday card's words (screens/bday, a club's switch in OrgChats.svelte), in their own file: out of the start bundle.
// w1..w5: the ready wishes; the server keeps their numbers (logic/bday.py WISHES), so a wish is reworded, never renumbered.
import { i18n, show } from './index.svelte';

const lines = [
  ['title', 'Открытка на день рождения', 'Туған күнге ашықхат', 'Birthday card'],
  ['w1', 'С днём рождения!', 'Туған күніңмен!', 'Happy birthday!'],
  ['w2', 'Пусть всё получится!', 'Бәрі ойыңдағыдай болсын!', 'May it all work out!'],
  ['w3', 'Здоровья и лёгкой сессии!', 'Денсаулық пен жеңіл сессия тілеймін!', 'Good health and easy finals!'],
  ['w4', 'Хорошо, что мы знакомы!', 'Танысқанымыз қандай жақсы!', 'Glad we know each other!'],
  ['w5', 'Побольше поводов для радости!', 'Қуаныш көп болсын!', 'More reasons to smile!'],

  // my page: the offer
  ['pitch', 'В твой день рождения люди подпишут тебе такую открытку.', 'Туған күніңде адамдар саған осындай ашықхатқа қол қояды.', 'On your birthday people will sign a card like this for you.'],
  ['hi', 'С днём рождения, {name}!', '{name}, туған күніңмен!', 'Happy birthday, {name}!'],
  ['byFriend', 'Твой друг', 'Досың', 'A friend'],
  ['byGroup', 'Твой одногруппник', 'Топтасың', 'A groupmate'],
  ['byClub', 'Кто-то из клуба', 'Клубтан біреу', 'Someone from a club'],
  ['date', 'День и месяц', 'Күні мен айы', 'Day and month'],
  ['mask', 'ДД.ММ', 'КК.АА', 'DD.MM'],
  ['noDate', 'Такой даты нет', 'Мұндай күн жоқ', 'There is no such date'],
  ['fromTg', 'Как в Telegram: {date}', 'Telegram-дағыдай: {date}', 'As in Telegram: {date}'],
  ['consent', 'Сохраняя дату, я соглашаюсь на хранение дня и месяца. Года нет. Кому её показывать, решу дальше отдельно. Удалить можно в любой момент.',
    'Күнді сақтай отырып, күні мен айының сақталуына келісемін. Жылы жоқ. Кімге көрсететінімді кейін бөлек шешемін. Кез келген уақытта жоюға болады.',
    'By saving I agree to the day and month being stored. No year. Who sees it I decide next, separately. I can delete it at any time.'],
  ['no', 'Нет, спасибо', 'Жоқ, рақмет', 'No, thanks'],
  ['noDone', 'Больше не предложим. Открытка есть в профиле.', 'Енді ұсынбаймыз. Ашықхат профильде тұр.', 'We won\'t offer it again. The card is in your profile.'],

  // my page: the date is there
  ['wait', 'Новая дата действует через 7 дней. Открытка — одна в год.', 'Жаңа күн 7 күннен кейін іске қосылады. Жылына бір ашықхат.', 'A new date counts after 7 days. One card a year.'],
  ['later', 'В этот раз открытка уже была. Следующая — в следующем году.', 'Бұл жолы ашықхат болып қойды. Келесісі — келер жылы.', 'You have had this year\'s card. The next one comes next year.'],
  ['change', 'Изменить дату', 'Күнді өзгерту', 'Change the date'],
  ['who', 'Кому показать', 'Кімге көрсету', 'Who may know'],
  ['friends', 'Друзьям в приложении', 'Қосымшадағы достарға', 'Friends in the app'],
  ['friendsNote', 'В этот день они увидят открытку в твоём профиле и смогут подписать.', 'Сол күні олар профиліңнен ашықхатты көріп, қол қоя алады.', 'On the day they see the card in your profile and can sign it.'],
  ['chats', 'Поздравить в чате', 'Чатта құттықтау', 'Greet me in a chat'],
  ['small', 'В день рождения', 'Туған күні', 'On the day'],
  ['big', 'В понедельник, вместе с другими на неделе', 'Дүйсенбіде, аптадағы басқалармен бірге', 'On Monday, with the others that week'],
  ['grew', 'Чат стал другого размера: разреши ещё раз', 'Чаттың көлемі өзгерді: қайта рұқсат бер', 'The chat changed size: allow it again'],
  ['chatsNote', 'Бот назовёт твоё имя, участники смогут подписать открытку. Можно выбрать один небольшой чат и один большой. В большом — если за последние 60 дней там есть твои сообщения.',
    'Бот атыңды атайды, қатысушылар ашықхатқа қол қоя алады. Бір шағын және бір үлкен чат таңдауға болады. Үлкенінде — соңғы 60 күнде жазған болсаң.',
    'The bot says your name and members can sign the card. You can pick one small chat and one big one. In the big one, only if you wrote there in the last 60 days.'],
  ['noChats', 'Здесь появятся твои чаты, где включены поздравления', 'Мұнда құттықтау қосылған чаттарың шығады', 'Your chats with greetings on will show here'],
  ['notIn', 'Telegram не нашёл тебя в этом чате', 'Telegram сені бұл чаттан таппады', 'Telegram didn\'t find you in this chat'],
  ['changed', 'Чат изменился, посмотри ещё раз', 'Чат өзгерді, қайта қара', 'The chat has changed, look again'],
  ['mine', 'Моя открытка', 'Менің ашықхатым', 'My card'],
  ['app', 'Пусть этот год будет добрым к тебе.', 'Бұл жыл саған жайлы болсын.', 'May this year be kind to you.'],
  ['forget', 'Забыть мой день рождения', 'Туған күнімді ұмыту', 'Forget my birthday'], // the policy names this button
  ['forgetAsk', 'Удалить дату, разрешения и открытку?', 'Күнді, рұқсаттарды және ашықхатты жою керек пе?', 'Delete the date, permissions and card?'],
  ['forgetText', 'Имя уйдёт и из поздравлений, которые бот уже отправил.', 'Атың бот жіберіп қойған құттықтау\u00ADлардан да алынады.', 'Your name also leaves the greetings the bot has already sent.'],
  ['forgot', 'Удалено', 'Жойылды', 'Deleted'],

  // a chat I run
  ['run', 'Включить в своём чате', 'Өз чатымда қосу', 'Turn on in a chat I run'],
  ['runCap', 'Чаты, где я админ', 'Мен админ болған чаттар', 'Chats I run'],
  ['runNote', 'До 150 человек — одно сообщение в день рождения, больше — одно в понедельник. Бот называет только тех, кто сам разрешил, а без дней рождения молчит. Выключить можно в любой момент.',
    '150 адамға дейін — туған күні бір хабар, одан көп болса — дүйсенбіде бір хабар. Бот тек өзі рұқсат бергендерді атайды, туған күн болмаса үндемейді. Кез келген уақытта өшіруге болады.',
    'Up to 150 people: one message on the day. More: one on Monday. The bot names only those who allowed it, and says nothing when there are no birthdays. You can turn it off at any time.'],
  ['runNone', 'Нет чатов, где и ты, и бот — админы. Клубные чаты включают в Студии.', 'Сен де, бот та админ болған чат жоқ. Клуб чаттары Студияда қосылады.', 'No chats where both you and the bot are admins. Club chats are turned on in Studio.'],
  ['org', 'Дни рождения', 'Туған күндер', 'Birthdays'],
  ['rights', 'Сделай бота админом этой группы', 'Ботты осы топтың админі ет', 'Make the bot an admin of this group'],
  ['taken', 'Этот чат ведёт другой клуб', 'Бұл чатты басқа клуб жүргізеді', 'Another club runs this chat'],

  // signing
  ['sign', 'Подписать открытку', 'Ашықхатқа қол қою', 'Sign the card'],
  ['signNote', 'Выбери пожелание. Твоё имя и его увидит только тот, чья открытка.', 'Тілек таңда. Атың мен тілекті тек ашықхат иесі көреді.', 'Pick a wish. Only the card\'s owner sees it and your name.'],
  ['takeBack', 'Снять подпись', 'Қолды алып тастау', 'Take my name off'],
  ['week', 'На этой неделе', 'Осы аптада', 'This week'],
  ['signed', 'Мои подписи', 'Мен қол қойған ашықхаттар', 'Cards I signed'],
  ['yours','Это твоя открытка', 'Бұл сенің ашықхатың', 'This card is yours'],
  ['open', 'Открыть', 'Ашу', 'Open'],
  ['closed', 'Эта открытка уже закрыта', 'Бұл ашықхат жабылған', 'This card is closed'],
  ['want', 'Хочешь такую же?', 'Осындай керек пе?', 'Want one too?'],
  ['wantGo', 'Указать дату', 'Күнді енгізу', 'Add my date'],
] as const;

const words = Object.fromEntries(lines.map(([key, ru, kk, en]) => [key, { ru, kk, en }]));
export type BdayWord = typeof lines[number][0];
export const bw = (key: BdayWord, vars?: Record<string, string>) => show(words[key][i18n.lang], undefined, vars);
