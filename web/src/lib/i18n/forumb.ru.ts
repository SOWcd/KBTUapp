// The words of the Forum's own screens (screens/forum: Feed, Post, Thread, Field, Write), read with fw() (forumb.ts) by their chunk, out of the
// start bundle. The rules of ru.ts hold: this file defines the keys, forumb.kk.ts and forumb.en.ts match it in order.
const ru = {
  'forumb.write': "Что нового?",
  'forumb.answerAs': "Ответить как {name}",
  'forumb.answerAnon': "Ответить анонимно",
  'forumb.maskOnly': "Здесь можно ответить только под маской",
  'forumb.anon': "Анонимно",
  'forumb.face': "Писать анонимно",
  'forumb.from': "Написать от имени",
  'forumb.clubNote': "Все видят клуб. Кто написал, видят только команда клуба и основатель приложения.",
  'forumb.by': "Автор: {name}",
  'forumb.poll': "Опрос",
  'forumb.option': "Вариант {n}",
  'forumb.days': "{n} дн.",
  'forumb.remove': "Убрать",
  'forumb.read': "Дальше уже прочитано",
  'forumb.empty': "Пока тихо",
  'forumb.emptyText': "Напиши первым",
  'forumb.reply': "Ответить",
  'forumb.show': "Показать",
  'forumb.send': "Отправить",
  'forumb.first': "Ответить первым",
  'forumb.pollAsk': "Добавить опрос",
  'forumb.mc.lead': "Minecraft‑сервер КБТУ",
  'forumb.mc.row': "Постройки и координаты",
  'forumb.mc.share': "Показать постройку",
  'forumb.mc.spot': "Координаты",
  'forumb.mc.spotHint': "Сначала координаты: X Y Z",
  'forumb.mc.words': "Пара слов о постройке",
  'forumb.mc.world': "Мир",
  'forumb.mc.overworld': "Обычный мир",
  'forumb.mc.nether': "Незер",
  'forumb.mc.end': "Энд",
  'forumb.mc.copy': "Скопировать координаты",
  'forumb.mc.copied': "Координаты скопированы",
  'forumb.mc.empty': "Построек пока нет",
  'forumb.mc.emptyText': "Покажи свою первым",
};

export type ForumbDict = Record<keyof typeof ru, string>;
export type ForumbKey = keyof typeof ru;
export default ru as ForumbDict;
