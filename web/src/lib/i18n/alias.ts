// Alias's words (screens/games/Alias.svelte), in its own chunk as chess.ts's are. The cards' words: aliasWords.ts.
import { i18n, show } from './index.svelte';

const lines = [
  ["title", "Алиас", "Алиас", "Alias"],
  ["about", "Объясни слово команде, не называя его. Чем больше слов за раунд, тем ближе победа.", "Сөзді атамай, командаңа түсіндір. Раундта неғұрлым көп сөз тапсаңдар, жеңіс соғұрлым жақын.", "Explain the word to your team without saying it. The more words per round, the closer the win."],
  ["aboutCroc", "Покажи слово жестами, без слов и звуков. Команда угадывает.", "Сөзді үнсіз, тек қимылмен көрсет. Командаң табады.", "Act the word out with no words or sounds. Your team guesses."],
  ["f.players", "От 4 игроков", "4 ойыншыдан", "4+ players"],
  ["f.phone", "Один телефон на всех", "Бәріне бір телефон", "One phone for all"],
  ["line", "Один телефон", "Бір телефон", "One phone"],
  ["mode","Режим", "Режим", "Mode"],
  ["modeAlias", "Словами", "Сөзбен", "Explain"],
  ["modeCroc", "Крокодил", "Крокодил", "Charades"],
  ["teams", "Команды", "Командалар", "Teams"],
  ["round", "Раунд", "Раунд", "Round"],
  ["sec", "{n} с", "{n} с", "{n} s"],
  ["goal", "До победы", "Жеңіске дейін", "To win"],
  ["pts", "{n} слов", "{n} сөз", "{n} words"],
  ["less", "Меньше", "Азырақ", "Less"],
  ["more", "Больше", "Көбірек", "More"],
  ["start", "Начать", "Бастау", "Start"],
  ["team", "Команда {n}", "{n}-команда", "Team {n}"],
  ["pass", "Телефон тому, кто объясняет", "Телефонды түсіндіретін адамға бер", "Hand the phone to the explainer"],
  ["passCroc", "Телефон тому, кто показывает", "Телефонды көрсететін адамға бер", "Hand the phone to the actor"],
  ["go", "Поехали", "Кеттік", "Go"],
  ["got", "Угадали", "Тапты", "Got it"],
  ["skip", "Пропустить", "Өткізу", "Skip"],
  ["count", "Угадано: {n}", "Табылды: {n}", "Guessed: {n}"],
  ["left", "Осталось {time}", "{time} қалды", "{time} left"],
  ["scores", "Счёт", "Есеп", "Score"],
  ["won", "{team} победила", "{team} жеңді", "{team} wins"],
  ["again", "Ещё раз", "Тағы да", "Play again"],
] as const;
const words = Object.fromEntries(lines.map(([key, ru, kk, en]) => [key, { ru, kk, en }]));
export type AliasWord = typeof lines[number][0];
export const aw = (key: AliasWord, vars?: Record<string, string | number>) => show(words[key][i18n.lang], undefined, vars);
