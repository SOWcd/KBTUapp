"""Pages and files the server writes: the public forms, the Microsoft sign-in page, the Wallet pass, admissions' calendar
and mail, certificates, and the bot's command menu."""
from __future__ import annotations


# /f/<slug>, a public form (logic/forms.py): the page's own words; the form's are its spec's. A browser outside
# Telegram, no account; the spec's "lang" picks the set.
FORM_PAGE = {
    "ru": {"openApp": "Открыть в KBTU App", "research": "Это исследование для подтверждённых студентов. Ответить один раз можно в приложении, в разделе «Исследования» Форума.",
           "anon": "Анонимно", "other": "Другое", "otherHint": "Свой вариант", "many": "Можно выбрать несколько",
           "required": "Ответьте на этот вопрос", "send": "Отправить", "thanks": "Спасибо!", "made": "Сделано в KBTU App",
           "fail": "Не отправилось. Проверьте интернет и попробуйте ещё раз.", "full": "Сегодня ответов слишком много. Попробуйте завтра.",
           "shut": "Форма уже закрыта.", "empty": "Ответьте хотя бы на один вопрос.",
           "closed": ("Форма закрыта", "Ответы больше не принимаются. Спасибо за интерес!"),
           "none": ("Такой формы нет", "Проверьте ссылку: возможно, в ней опечатка.")},
    "kk": {"openApp": "KBTU App-та ашу", "research": "Бұл зерттеу расталған студенттерге арналған. Қосымшадағы Форумның «Зерттеулер» бөлімінде бір рет жауап беруге болады.",
           "anon": "Анонимді", "other": "Басқа", "otherHint": "Өз нұсқаңыз", "many": "Бірнешеуін таңдауға болады",
           "required": "Осы сұраққа жауап беріңіз", "send": "Жіберу", "thanks": "Рақмет!", "made": "KBTU App-та жасалған",
           "fail": "Жіберілмеді. Интернетті тексеріп, қайталап көріңіз.", "full": "Бүгін жауап тым көп. Ертең қайталап көріңіз.",
           "shut": "Форма жабылған.", "empty": "Кемінде бір сұраққа жауап беріңіз.",
           "closed": ("Форма жабық", "Жауаптар енді қабылданбайды. Қызығушылығыңызға рақмет!"),
           "none": ("Мұндай форма жоқ", "Сілтемені тексеріңіз: қате кеткен болуы мүмкін.")},
    "en": {"openApp": "Open in KBTU App", "research": "This study is for verified students. You can answer it once in the app: Forum → Research.",
           "anon": "Anonymous", "other": "Other", "otherHint": "Your own answer", "many": "Choose any that apply",
           "required": "Please answer this question", "send": "Submit", "thanks": "Thank you!", "made": "Made in KBTU App",
           "fail": "It didn't send. Check your connection and try again.", "full": "Too many answers today. Please try again tomorrow.",
           "shut": "This form is already closed.", "empty": "Please answer at least one question.",
           "closed": ("This form is closed", "It no longer takes answers. Thank you for your interest!"),
           "none": ("No such form", "Check the link: it may have a typo.")},
}

# /ms.html, where Microsoft sends a student back (msauth.py): the browser outside Telegram, its language picks the set.
# Each state: a title and a line. "ask"/"yes"/"here": the way in when the start link opens nothing ("stuck").
MS_PAGE = {
    "ru": {"wait": ("Секунду…", "Проверяем аккаунт КБТУ"),
           "ask": ("Привязать к Telegram {name}?", "Если это не твой Telegram, закрой страницу: кто-то прислал тебе свою ссылку."),
           "yes": "Привязать",
           "ok": ("Готово!", "Возвращаем в Telegram…"),
           "nope": ("Ничего не привязали", "Можешь просто закрыть эту страницу."),
           "fail": ("Не получилось", "Закрой страницу и попробуй ещё раз из приложения."),
           "linked": ("Аккаунт уже занят", "Этот аккаунт КБТУ привязан к другому Telegram. Напиши @Sowers, если это ошибка."),
           "otherMs": ("Уже подтверждено", "Твой профиль подтверждён другим аккаунтом КБТУ."),
           "notKbtu": ("Нужен аккаунт КБТУ", "Войди с логином вида s_familiya@kbtu.kz — личный или чужой аккаунт Microsoft не подойдёт. Вернись в приложение и попробуй снова."),
           "expired": ("Ссылка устарела", "Ссылка для входа живёт 15 минут. Вернись в приложение и нажми кнопку ещё раз."),
           "open": "Вернуться в Telegram",
           "okApp": ("Готово!", "Возвращаем в KBTU App…"), "openApp": "Вернуться в KBTU App",
           "stuck": "Не открывается?", "here": ("Готово!", "Закрой эту страницу и вернись в приложение.")},
    "kk": {"wait": ("Бір сәт…", "ҚБТУ аккаунты тексерілуде"),
           "ask": ("Telegram {name} аккаунтына байлайық па?", "Бұл сенің Telegram-ың болмаса, бетті жап: біреу саған өз сілтемесін жіберген."),
           "yes": "Байлау",
           "ok": ("Дайын!", "Telegram-ға қайтарамыз…"),
           "nope": ("Ештеңе байланбады", "Бұл бетті жаба бер."),
           "fail": ("Болмады", "Бетті жауып, қосымшадан қайта көр."),
           "linked": ("Аккаунт бос емес", "Бұл ҚБТУ аккаунты басқа Telegram-ға байланған. Қате болса, @Sowers-ке жаз."),
           "otherMs": ("Бұрыннан расталған", "Профилің басқа ҚБТУ аккаунтымен расталған."),
           "notKbtu": ("ҚБТУ аккаунты керек", "s_tegi@kbtu.kz түріндегі логинмен кір — жеке не басқа Microsoft аккаунты жарамайды. Қосымшаға оралып, қайта көр."),
           "expired": ("Сілтеменің мерзімі өтті", "Кіру сілтемесі 15 минут жарамды. Қосымшаға оралып, батырманы қайта бас."),
           "open": "Telegram-ға оралу",
           "okApp": ("Дайын!", "KBTU App-қа қайтарамыз…"), "openApp": "KBTU App-қа оралу",
           "stuck": "Ашылмай тұр ма?", "here": ("Дайын!", "Бұл бетті жауып, қосымшаға орал.")},
    "en": {"wait": ("One moment…", "Checking your KBTU account"),
           "ask": ("Link to Telegram {name}?", "If this isn't your Telegram, close this page: someone sent you their own link."),
           "yes": "Link",
           "ok": ("Done!", "Taking you back to Telegram…"),
           "nope": ("Nothing linked", "You can just close this page."),
           "fail": ("Didn't work", "Close this page and try again from the app."),
           "linked": ("Account taken", "This KBTU account is linked to another Telegram. Write to @Sowers if that's a mistake."),
           "otherMs": ("Already confirmed", "Your profile is confirmed with another KBTU account."),
           "notKbtu": ("A KBTU account is needed", "Sign in with a login like s_lastname@kbtu.kz — a personal or another organization's Microsoft account won't work. Go back to the app and try again."),
           "expired": ("The link expired", "A sign-in link lasts 15 minutes. Go back to the app and tap the button again."),
           "open": "Back to Telegram",
           "okApp": ("Done!", "Taking you back to KBTU App…"), "openApp": "Back to KBTU App",
           "stuck": "Doesn't open?", "here": ("Done!", "Close this page and go back to the app.")},
}

# The Apple Wallet pass (wallet.py): the badge QR every event's door takes
WALLET = {
    "ru": {"description": "Бейдж KBTU App", "name": "Имя", "no": "Номер", "howLabel": "Как пользоваться",
           "how": "Покажи QR на входе любого события KBTU App: по нему тебя отметят. Он только твой: не пересылай его."},
    "kk": {"description": "KBTU App бейджі", "name": "Аты", "no": "Нөмірі", "howLabel": "Қалай қолдану",
           "how": "QR-ды KBTU App-тың кез келген іс-шарасының кіреберісінде көрсет: сол арқылы сені белгілейді. Ол тек сенікі: ешкімге жіберме."},
    "en": {"description": "KBTU App badge", "name": "Name", "no": "Number", "howLabel": "How to use",
           "how": "Show the QR at the door of any KBTU App event: it checks you in. It is yours alone: don't send it to anyone."},
}

# The bot's command menu (Telegram's "/" list), per scope and language (bot_jobs._commands): groups get /all, private chats /start
# an applicant's interview as a calendar invite (logic/ako.py ics): its title and the line above the meeting link
AKO_ICS = {
    "ru": {"title": "Собеседование: {program} · {org}", "body": "Онлайн-собеседование в Microsoft Teams. Ссылка для входа:"},
    "kk": {"title": "Сұхбат: {program} · {org}", "body": "Microsoft Teams-тегі онлайн сұхбат. Кіру сілтемесі:"},
    "en": {"title": "Interview: {program} · {org}", "body": "Online interview in Microsoft Teams. Link to join:"},
}

# the same by e-mail (kbtu/akosend.py, only with AKO_MAIL_FROM): a subject per kind and one body; never the applicant's
# name or other typed words. {teams} is a line with the link, or nothing
AKO_MAIL = {
    "ru": {"booked": "Собеседование: {program}", "d1": "Собеседование через сутки: {program}", "h1": "Собеседование через час: {program}",
           "body": "Здравствуйте!\n\nВаше онлайн-собеседование в Microsoft Teams: {program}\n{when} (время Алматы)\n{teams}\n{ics}\n{org}", "ics": "Приглашение для календаря — во вложении.\n"},
    "kk": {"booked": "Сұхбат: {program}", "d1": "Сұхбатқа бір тәулік қалды: {program}", "h1": "Сұхбатқа бір сағат қалды: {program}",
           "body": "Сәлеметсіз бе!\n\nMicrosoft Teams-тегі онлайн сұхбатыңыз: {program}\n{when} (Алматы уақыты)\n{teams}\n{ics}\n{org}", "ics": "Күнтізбеге шақыру тіркемеде.\n"},
    "en": {"booked": "Interview: {program}", "d1": "Your interview is in a day: {program}", "h1": "Your interview is in an hour: {program}",
           "body": "Hello,\n\nYour online interview in Microsoft Teams: {program}\n{when} (Almaty time)\n{teams}\n{ics}\n{org}", "ics": "The calendar invite is attached.\n"},
}

# the member list's one-time code (logic/memberlist.py, only with MEMBERS_MAIL_FROM): the code and where it was asked, no name
MEMBER_MAIL = {
    "ru": {"subject": "Код подтверждения для {site}", "body": "Здравствуйте!\n\nВаш код для {site}: {code}\nОн действует 10 минут. Никому его не сообщайте.\n\nЕсли вы не запрашивали код, просто не отвечайте на это письмо."},
    "kk": {"subject": "{site} үшін растау коды", "body": "Сәлеметсіз бе!\n\n{site} үшін кодыңыз: {code}\nОл 10 минут жарамды. Оны ешкімге айтпаңыз.\n\nКодты сұрамаған болсаңыз, бұл хатқа жауап бермеңіз."},
    "en": {"subject": "Your confirmation code for {site}", "body": "Hello,\n\nYour code for {site}: {code}\nIt works for 10 minutes. Do not share it with anyone.\n\nIf you did not ask for a code, just ignore this message."},
}

# The issuer confirms this for every holder in the batch; the version, issuer and time stay on cert_runs.
CERT_CONSENT = {
    "ru": "Подтверждаю, что АКО получила согласие каждого владельца в этом списке на обработку данных сертификата и публикацию его статуса, имени владельца, программы, даты, номера и организации, выдавшей сертификат, по ссылке или QR-коду согласно разделу 17 политики конфиденциальности.",
    "kk": "Осы тізімдегі әрбір иесінің сертификат деректерін өңдеуге және құпиялылық саясатының 17-бөліміне сәйкес сілтеме немесе QR-код арқылы сертификаттың мәртебесін, иесінің аты-жөнін, бағдарламаны, күнін, нөмірін және сертификатты берген ұйымды жариялауға келісімін КББА алғанын растаймын.",
    "en": "I confirm that AKO obtained each holder's consent in this list to process their certificate data and publish its status, the holder's name, the program, date, number and issuing organization through a link or QR code under section 17 of the privacy policy.",
}

# the public page of a certificate an org issued (logic/certs.py page, /c/<code>)
CERT_PAGE = {
    "ru": {"title": "Проверка сертификата", "valid": "Сертификат действителен", "revoked": "Сертификат отозван",
           "none": "Сертификат не найден", "noneLine": "Проверьте ссылку или код на сертификате.",
           "name": "Владелец", "program": "Программа", "date": "Дата", "number": "Номер", "by": "Выдан"},
    "kk": {"title": "Сертификатты тексеру", "valid": "Сертификат жарамды", "revoked": "Сертификаттың күші жойылды",
           "none": "Сертификат табылмады", "noneLine": "Сертификаттағы сілтемені немесе кодты тексеріңіз.",
           "name": "Иесі", "program": "Бағдарлама", "date": "Күні", "number": "Нөмірі", "by": "Берген"},
    "en": {"title": "Certificate check", "valid": "The certificate is valid", "revoked": "The certificate was revoked",
           "none": "No such certificate", "noneLine": "Check the link or the code on the certificate.",
           "name": "Holder", "program": "Program", "date": "Date", "number": "Number", "by": "Issued by"},
}

COMMANDS = {
    "all_group_chats": {"ru": [("all", "Позвать всех участников клуба")], "kk": [("all", "Клубтың барлық мүшелерін шақыру")],
                        "en": [("all", "Call all the club's members")]},
    "all_private_chats": {"ru": [("start", "Открыть KBTU App")], "kk": [("start", "KBTU App ашу")], "en": [("start", "Open KBTU App")]},
}
