// What the assistant is doing while its answer is on the way, in words: the server says which reading it is and of what
// (logic/assistant_live.py), this says it differently each time. Out of ru.ts, kk.ts and en.ts: only the assistant's own
// chunk reads it. {x} is the room or the document; a line with it is used only when there is one.
import type { AssistStep } from '../api/types';

type Lang = 'ru' | 'kk' | 'en';
export const DOING: Record<Lang, Record<AssistStep, readonly string[]>> = {
  ru: {
    card: ['Читаю страницу', 'Смотрю, что на странице', 'Вчитываюсь в страницу', 'Беру всё со страницы'],
    places: ['Ищу {x} на плане', 'Смотрю, где {x}', 'Иду по этажам к {x}', 'Нахожу {x} на карте', 'Открываю план здания', 'Смотрю кабинеты', 'Сверяюсь с картой', 'Прохожусь по этажам'],
    timetable: ['Смотрю твоё расписание', 'Проверяю пары', 'Листаю твою неделю', 'Сверяюсь с расписанием', 'Считаю пары'],
    events: ['Смотрю афишу', 'Листаю события', 'Проверяю, что намечается', 'Перебираю афишу', 'Смотрю даты событий'],
    clubs: ['Смотрю клубы', 'Обхожу клубы', 'Читаю, чем живут клубы', 'Перебираю клубы', 'Листаю страницы клубов'],
    docs: ['Читаю «{x}»', 'Листаю «{x}»', 'Нашёл место в «{x}»', 'Выписываю из «{x}»', 'Читаю ответы студентам', 'Смотрю, что уже спрашивали', 'Нашёл похожий вопрос', 'Сверяюсь с базой вопросов'],
    thinking: ['Думаю', 'Подбираю слова', 'Складываю ответ', 'Собираю мысль', 'Формулирую', 'Отсекаю лишнее', 'Свожу всё вместе', 'Пишу покороче', 'Взвешиваю', 'Соображаю', 'Прикидываю', 'Навожу порядок в фактах', 'Выбираю главное', 'Довожу до ума', 'Ищу слова попроще', 'Перечитываю вопрос'],
  },
  kk: {
    card: ['Бетті оқып жатырмын', 'Бетте не бар екенін қараймын', 'Бетке үңіліп отырмын', 'Беттен керегін аламын'],
    places: ['Жоспардан {x} іздеймін', '{x} қайда екенін қараймын', 'Қабаттармен {x} іздеп барамын', 'Картадан {x} табамын', 'Ғимарат жоспарын ашамын', 'Кабинеттерді қараймын', 'Картамен салыстырамын', 'Қабаттарды аралаймын'],
    timetable: ['Кестеңді қарап жатырмын', 'Сабақтарды тексеремін', 'Аптаңды парақтаймын', 'Кестемен салыстырамын', 'Сабақтарды санаймын'],
    events: ['Афишаны қараймын', 'Іс-шараларды парақтаймын', 'Не жоспарланғанын тексеремін', 'Афишаны шолып жатырмын', 'Іс-шара күндерін қараймын'],
    clubs: ['Клубтарды қараймын', 'Клубтарды аралаймын', 'Клубтар немен айналысатынын оқимын', 'Клубтарды шолып жатырмын', 'Клуб беттерін парақтаймын'],
    docs: ['«{x}» оқып жатырмын', '«{x}» парақтаймын', '«{x}» ішінен тауып алдым', '«{x}» ішінен жазып аламын', 'Студенттерге берілген жауаптарды оқимын', 'Бұрын не сұрағанын қараймын', 'Ұқсас сұрақ таптым', 'Сұрақтар базасымен салыстырамын'],
    thinking: ['Ойланып жатырмын', 'Сөз таңдаймын', 'Жауапты құрастырамын', 'Ойымды жинақтаймын', 'Тұжырымдаймын', 'Артығын алып тастаймын', 'Бәрін біріктіремін', 'Қысқарақ жазамын', 'Таразылаймын', 'Ой жүгіртемін', 'Шамалап көремін', 'Фактілерді реттеймін', 'Ең маңыздысын таңдаймын', 'Соңына жеткіземін', 'Оңайырақ сөз іздеймін', 'Сұрақты қайта оқимын'],
  },
  en: {
    card: ['Reading the page', 'Looking at what the page says', 'Going through the page', 'Taking the facts off the page'],
    places: ['Looking for {x} on the plan', 'Checking where {x} is', 'Walking the floors to {x}', 'Finding {x} on the map', 'Opening the building plan', 'Looking through the rooms', 'Checking the map', 'Walking the floors'],
    timetable: ['Looking at your timetable', 'Checking your classes', 'Leafing through your week', 'Checking it against the timetable', 'Counting classes'],
    events: ['Looking at what’s on', 'Leafing through events', 'Checking what’s coming up', 'Going through the events', 'Checking event dates'],
    clubs: ['Looking at the clubs', 'Doing the rounds of the clubs', 'Reading what the clubs are up to', 'Going through the clubs', 'Leafing through club pages'],
    docs: ['Reading “{x}”', 'Leafing through “{x}”', 'Found the place in “{x}”', 'Noting it down from “{x}”', 'Reading answers to students', 'Checking what others asked', 'Found a similar question', 'Checking the question base'],
    thinking: ['Thinking', 'Picking the words', 'Putting the answer together', 'Gathering my thoughts', 'Wording it', 'Cutting the extra', 'Bringing it together', 'Making it shorter', 'Weighing it up', 'Working it out', 'Sizing it up', 'Sorting the facts', 'Choosing what matters', 'Polishing it', 'Finding simpler words', 'Rereading your question'],
  },
};

/** The step in words this conversation hasn't used yet (all used: that pool starts over). */
export function doing(lang: Lang, step: AssistStep, about: string | undefined, used: Set<string>): string {
  const x = about && about.length <= 40 ? about : '', all = DOING[lang][step];
  const named = all.filter((s) => s.includes('{x}')), pool = x && named.length ? named : all.filter((s) => !s.includes('{x}'));
  let left = pool.filter((s) => !used.has(s));
  if (!left.length) { pool.forEach((s) => used.delete(s)); left = pool; }
  const s = left[Math.floor(Math.random() * left.length)];
  used.add(s);
  return s.replace('{x}', x);
}
