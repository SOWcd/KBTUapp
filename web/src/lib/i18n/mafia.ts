// Mafia's words (screens/games/Mafia.svelte), in its own chunk as chess.ts's are.
import { i18n, show } from './index.svelte';

const lines = [
  ["title", "Мафия", "Мафия", "Mafia"],
  ["about", "Город засыпает, просыпается мафия. Раздай роли с одного телефона, а игру ведёт ведущий.", "Қала ұйықтайды, мафия оянады. Рөлдерді бір телефоннан тарат, ойынды жүргізуші жүргізеді.", "The city sleeps, the mafia wakes. Deal the roles from one phone; a host runs the game."],
  ["f.players", "От 4 игроков и ведущий", "4 ойыншыдан және жүргізуші", "4+ players and a host"],
  ["f.phone", "Один телефон на всех", "Бәріне бір телефон", "One phone for all"],
  ["line", "Нужен ведущий", "Жүргізуші керек", "Needs a host"],
  ["players","Игроки", "Ойыншылар", "Players"],
  ["mafia", "Мафия", "Мафия", "Mafia"],
  ["doctor", "Доктор", "Дәрігер", "Doctor"],
  ["detective", "Комиссар", "Комиссар", "Detective"],
  ["citizen", "Мирный житель", "Бейбіт тұрғын", "Citizen"],
  ["less", "Меньше", "Азырақ", "Less"],
  ["more", "Больше", "Көбірек", "More"],
  ["deal", "Раздать роли", "Рөлдерді тарату", "Deal the roles"],
  ["player", "Игрок {n}", "{n}-ойыншы", "Player {n}"],
  ["of", "{n} из {total}", "{n} / {total}", "{n} of {total}"],
  ["hold", "Держи, чтобы увидеть роль", "Рөліңді көру үшін басып тұр", "Hold to see your role"],
  ["role", "Твоя роль", "Сенің рөлің", "Your role"],
  ["hint.mafia", "Ночью выбираете жертву. Днём не выдай себя.", "Түнде құрбан таңдайсыңдар. Күндіз өзіңді байқатпа.", "At night you pick a victim. By day, don't give yourself away."],
  ["hint.doctor", "Каждую ночь спасаешь одного игрока.", "Әр түнде бір ойыншыны құтқарасың.", "Each night you save one player."],
  ["hint.detective", "Каждую ночь проверяешь одного игрока.", "Әр түнде бір ойыншыны тексересің.", "Each night you check one player."],
  ["hint.citizen", "Днём ищи мафию и голосуй.", "Күндіз мафияны ізде де, дауыс бер.", "By day, look for the mafia and vote."],
  ["pass", "Запомни роль и передай телефон дальше", "Рөліңді есте сақта да, телефонды әрі қарай бер", "Remember your role and pass the phone on"],
  ["next", "Дальше", "Келесі", "Next"],
  ["toHost", "Телефон ведущему", "Телефонды жүргізушіге бер", "Hand the phone to the host"],
  ["hostOnly", "Дальше только для ведущего: там все роли.", "Әрі қарай тек жүргізушіге: онда барлық рөл бар.", "Host only from here: every role is shown."],
  ["open", "Открыть роли", "Рөлдерді ашу", "Show the roles"],
  ["host", "Ведущий", "Жүргізуші", "Host"],
  ["alive", "Мафия {m} · мирные {c}", "Мафия {m} · бейбіт {c}", "Mafia {m} · city {c}"],
  ["tapOut", "Нажми на игрока, когда он выбыл", "Ойыншы шыққанда оны бас", "Tap a player when they are out"],
  ["out", "выбыл", "шықты", "out"],
  ["night", "Ночь: мафия, затем доктор, затем комиссар", "Түн: мафия, сосын дәрігер, сосын комиссар", "Night: mafia, then doctor, then detective"],
  ["win.city", "Город победил", "Қала жеңді", "The city wins"],
  ["win.mafia", "Мафия победила", "Мафия жеңді", "The mafia wins"],
  ["again", "Новая игра", "Жаңа ойын", "New game"],
  ["againAsk", "Эта игра ещё идёт. Роли раздадутся заново.", "Бұл ойын әлі жүріп жатыр. Рөлдер қайта таратылады.", "This game is still on. The roles will be dealt again."],
] as const;
const words = Object.fromEntries(lines.map(([key, ru, kk, en]) => [key, { ru, kk, en }]));
export type MafiaWord = typeof lines[number][0];
export const mw = (key: MafiaWord, vars?: Record<string, string | number>) => show(words[key][i18n.lang], undefined, vars);
