// The words of the Forum's own screens (screens/forum: Feed, Post, Thread, Field, Write), read with fw() (forumb.ts) by their chunk, out of the
// start bundle. The rules of ru.ts hold: this file defines the keys, forumb.kk.ts and forumb.en.ts match it in order.
const ru = {
  'forumb.write': "Что нового?",
  'forumb.answerAs': "Ответить как {name}",
  'forumb.answerAnon': "Ответить анонимно",
  'forumb.maskOnly': "На свой пост под маской отвечает только маска",
  'forumb.anon': "Анонимно",
  'forumb.face': "Писать анонимно",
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
};

export type ForumbDict = Record<keyof typeof ru, string>;
export type ForumbKey = keyof typeof ru;
export default ru as ForumbDict;
