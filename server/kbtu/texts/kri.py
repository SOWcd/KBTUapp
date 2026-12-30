"""The assistant's own words (logic/assistant_quick.py): what it says at once, with no model: hello, thanks, rudeness, who
it is, what it knows of the student, a wing of the building, a room, a place. Patterns run over a folded text (lower case,
no punctuation, runs of a letter cut). [NAME] and the like are filled in on our server and never leave it."""
from __future__ import annotations

LANGS = ("ru", "kk", "en")

# ------------------------------------------------------------ what a message is
# words round the matter that change nothing: cut from both ends
FILLER = {
    "ru": "скажи пожалуйста|подскажи пожалуйста|скажи|подскажи|пожалуйста|пожалуиста|плиз|пж|пжл|слушай|слуш|а|ну|блин|вообще|кстати|короче|кри|бро|братан",
    "kk": "айтшы|айтып жіберші|өтінем|өтініш|көмектесші|ал|бауырым|кри",
    "en": "please|pls|plz|hey kri|can you tell me|could you tell me|tell me|do you know|so|well|kri|bro",
}
HELLO = {
    "ru": r"привет(ик|ики|ствую)?|приветик|прив|хай|здаров|здарова|здорово|здравствуй(те)?|салют|йо|ку|добр(ое утро|ый день|ый вечер)|доброго времени суток",
    "kk": r"с[әа]лем(етс[іи]з бе|етсің бе)?|ассалаумағалейкум|ассаламу алейкум|қайырлы (таң|күн|кеш)|салам|salem|salam|s[aә]lem",
    "en": r"hi|hello|hey|hiya|yo|sup|good (morning|afternoon|evening)|hi there|hello there",
}
HOW = {
    "ru": r"как (дела|ты|жизнь|сам|оно|настроение)|че как|чё как|как поживаешь|что делаешь|че делаешь",
    "kk": r"қалай(сың|сын)|қалың қалай|жағдай(ың)? қалай|қалдарың қалай|не істеп жатырсың|qalaysyn|qalaisyn",
    "en": r"how are you( doing)?|hows it going|whats up|how do you do|how is it going",
}
THANKS = {
    "ru": r"спасиб(о|ки|о большое|о огромное)|большое спасибо|спс|благодарю|пасиб|пасиба|сенкс|от души|ты лучший|ты крут(ой)?|красава|красавчик",
    "kk": r"ра[хқ]мет( саған)?|көп рахмет|көп рақмет|рахмет көп|rahmet|raqmet|жарайсың",
    "en": r"thanks?( you)?( so much| a lot)?|thank you( so much| very much)?|thx|ty|you(re| are) (the best|great|awesome|cool)",
}
BYE = {
    "ru": r"пока|пока пока|до свидания|до встречи|спокойной ночи|доброй ночи|бывай",
    "kk": r"сау бол|қош бол|көріскенше|қайырлы түн|сау болыңыз",
    "en": r"bye|bye bye|goodbye|good night|see you|see ya|cya",
}
OK = {
    "ru": r"ок|окей|ладно|понял|поняла|понятно|ясно|хорошо|норм|супер|отлично|класс|круто",
    "kk": r"жарайды|түсінікті|түсіндім|жақсы|керемет",
    "en": r"ok|okay|got it|i see|great|cool|nice|perfect",
}
WHO = {
    "ru": r"(ты кто|кто ты)( такой| такая)?|как тебя зовут|твое имя|ты (бот|робот|человек|живой|ии|нейросеть|gpt|чат ?гпт|chatgpt)|что ты такое|расскажи о себе|представься",
    "kk": r"сен кімсің|кімсің|(сенің )?атың кім|сен (бот|робот|адам)(сың ба| ма|сың)?|өзің туралы айт|sen kimsin|atyn kim",
    "en": r"who are you|what are you|whats your name|what is your name|are you (a |an )?(bot|robot|human|real|ai|person|chatgpt|gpt)|introduce yourself|tell me about yourself",
}
CAN = {
    "ru": r"(что|че) ты (умеешь|можешь|знаешь)|чем (ты )?(можешь )?помо(чь|жешь)|(что|че) умеешь|зачем ты нужен",
    "kk": r"не істей аласың|не білесің|қалай көмектесе аласың",
    "en": r"what can you do|how can you help( me)?|what do you know",
}
NAME = {
    "ru": r"как меня зовут|(какое )?мое имя|как мое имя|ты знаешь как меня зовут|знаешь мое имя|ты знаешь мое имя|почему ты не знаешь мое имя|почему ты не знаешь как меня зовут|ты меня знаешь",
    "kk": r"(менің )?атым кім|менің есімім кім|атымды білесің бе|мені танисың ба|menin atym kim|atym kim",
    "en": r"whats my name|what is my name|do you know my name|my name|say my name|do you know me",
}
ME = {
    "ru": r"кто я|(на )?каком я курсе|я на каком курсе|какой я курс|какой у меня курс|мой курс|(из |в )?какой я школ(ы|е)|какая у меня школа|моя школа|мой профиль|что ты (обо|про) мн(е|я) знаешь|что ты знаешь (обо|про) мн(е|я)|какой мой факультет|на каком я факультете",
    "kk": r"мен кіммін|мен нешінші курстамын|(менің )?курсым қандай|мен қай мектептенмін|менің мектебім|мен туралы не білесің|профилім",
    "en": r"who am i|what year am i( in)?|what is my (year|school|profile)|whats my (year|school|profile)|my (school|year|profile)|which school am i in|what school am i in|what do you know about me",
}
CLUBS = {
    "ru": r"мои клубы|(в )?каких (я )?клубах (я )?(состою)?|в каких клубах я состою|какие у меня клубы|в каком я клубе|в каком клубе я|где я состою",
    "kk": r"(менің )?клубтарым( қандай)?|мен қай клубтамын|мен қандай клубтардамын|қай клубтарда тұрамын",
    "en": r"my clubs|what clubs am i in|which clubs am i in|what are my clubs|am i in any clubs?",
}
TICKETS = {
    "ru": r"(где )?мо(и|й) билет(ы)?|(есть (ли )?)?у меня (есть )?билет(ы)?|какие у меня билеты|куда я записан(а)?|на что я записан(а)?|на какие (события|ивенты|мероприятия) я записан(а)?|куда я иду",
    "kk": r"(менің )?билет(ім|терім)( бар ма| қандай| қайда)?|мен қайда жазылдым|мен қандай іс шараларға жазылдым",
    "en": r"my tickets?|what tickets do i have|do i have (any )?tickets?|what am i (signed up|registered) for|where are my tickets",
}
BADGES = {
    "ru": r"мои (значки|награды|бейджи|ачивки|достижения|медали)|какие у меня (значки|награды|бейджи|ачивки|достижения|медали)|сколько у меня (значков|наград|ачивок|медалей)",
    "kk": r"(менің )?(марапаттарым|белгілерім|жетістіктерім|медальдарым)( қандай)?",
    "en": r"my (badges|awards|achievements|medals)|what (badges|awards|achievements|medals) do i have|how many (badges|awards) do i have",
}
CONTACTS = {
    "ru": r"(какой )?(у меня |мой )(айди|id|ид|студак|номер телефона|телефон|емейл|email|имейл)|(какая )?(у меня |моя )(почта|корпоративная почта)|мой студенческий( номер)?",
    "kk": r"(менің )?(айдиім|id ім|поштам|телефон нөмірім|нөмірім)( қандай)?",
    "en": r"(whats |what is )?my (student )?(id|email|mail|phone|phone number)( number)?",
}
# rudeness to the assistant: every word is from this list, and it is said to it: "you", "bot" or a plain "shut up". "So stupid" with nobody
# named, or with "I" in it, may be about the student: the model's
RUDE = {
    "ru": (r"туп(ой|ая|ое|ица|орылый|ишь)|дурак|дура|идиот|дебил|даун|кретин|придурок|лох|бесполезн(ый|ая|ое)|отстой|говно|хуйня|хуе?вый|пидор(ас)?|мудак|сука|чмо|урод|нах(уй)?|нахер|заткнись|отвали|отстань|завали|ебанутый|ебаный|долбо[её]б|долбаеб|лошара|клоун|бездарь|бестолковый|глупый|бесишь|задолбал|достал",
           r"ты|тебя|тебе|такой|такая|такое|че|что|же|ну|и|самый|самая|реально|просто|очень|вообще|блин|бот|кри|почему|какой|пошел|иди|в|на|жопу|как|пробка|совсем|полный|пиздец|блять|бля|ии",
           r"ты|тебя|бот|кри|иди|пошел|заткнись|отвали|отстань|завали|бесишь"),
    "kk": (r"ақымақ(сың)?|ақылсыз|топас(сың)?|миғұла|есек|жексұрын|пайдасыз|кет|жоғал|akymak|aqymaq",
           r"сен|сені|сондай|бот|неге|кри|қандай|өте|нағыз|екенсің|ғой|әрі|нақты|sen|sin|sing",
           r"сен|сені|бот|кри|ақымақсың|топассың|екенсің|кет|жоғал|sen"),
    "en": (r"stupid|dumb|idiot|moron|useless|trash|garbage|suck|sucks|fuck|shut|loser|worst|annoying|jerk|bitch|asshole|dumbass",
           r"you|your|youre|u|r|are|a|an|the|so|such|bot|kri|up|off|is|really|very|just|ai|why|app|damn|piece|of|shit|totally|completely",
           r"you|youre|u|bot|kri|shut"),
}
RUDE_SAID = {"ru": r"(я )?(тебя ненавижу|ненавижу тебя)|ты меня (уже )?(достал|задолбал|бесишь)", "kk": r"(мен )?сені жек көремін", "en": r"i (really )?hate you"}
# a line of these alone asks nothing (assistant_quick.aside): more rude words, and what may stand round one
RUDE_MORE = r"козел|баран|тварь|мразь|скотина|дерьмо|черт|жопа|боқ|малғұн|wtf|crap|damn|hell"
RUDE_ROUND = r"да|уже|мать|твою|эй|ой|ах|енді|oh|hey|man|it|no|what"
# a hard time spoken of (assistant_quick.hard), generous on purpose: a false match only lets the model read the whole talk
HARD = (r"бо[юи]сь|страшно|завалил|провалил|отчисл|плохо|хуево|хреново|груст|одинок|нет друзей|устал|выгор|плач|плак|депресс|тревог|паник|больше не могу|ненавижу себя|умер|смерт|болит|больно|тяжело|расстал|бросил|"
        r"қорқ|қиын|жалғыз|шаршад|жыла|құла[пд]|шығарып|қайтыс|ауыр|мұңды|досым жоқ|"
        r"afraid|scared|failed|failing|expel|lonely|alone|no friends|tired|burn ?out|cry|depress|anxi|panic|can ?'?t take|hate myself|died|death|hurt|hard for me|broke up|sad\b|awful|terrible")
# asked what a word means, not where it is: only a wing's code is answered here
DEFINE = r"что такое|что значит|что за|расшифруй|деген не|дегеніміз не|degen ne|what is|whats|what does|means?"

# asking where or what a place is: cut from both ends too; "asked" then
ASK = {
    "ru": r"где можно|можно|где находится|где находятся|где тут|где здесь|где у нас|где это|где|это где|находится|находятся|как найти|как пройти|как попасть|как дойти|как добраться|куда идти|покажи( на карте)?|на карте|что такое|что значит|что за|что это за|это что|это|что это|на каком этаже( находится)?|какой этаж|в каком крыле|расшифруй|до|в|во|к|ко|на|наш|наша|мне нужен|мне нужна|мне надо|ищу|открой",
    "kk": r"қайда орналасқан|қайда|қай жерде|қай қабатта|қалай барамын|қалай барсам болады|қалай баруға болады|қалай табамын|қалай табуға болады|деген не|дегеніміз не|бұл не|көрсет|картада|орналасқан|іздеп жүрмін|qayda|qaida|qai jerde|qay jerde|degen ne",
    "en": r"where is|wheres|where are|where s|where can i find|where|what is|whats|what does|mean|how do i get to|how can i get to|how to get to|how to find|how do i find|find|show me|show|the|a|which floor is|what floor is|on the map|located|on|i need|to|at|take me to",
}
ROOM = r"аудитори(я|и|ю)|ауд|кабинет(а|е)?|каб|комната|комнату|аудиториясы|кабинеті|бөлме(сі)?|room|aud|auditorium|office|cabinet"
FLOOR = r"(этаж(е|а)?|қабат(ы|та)?|floor|flr)"
WINGS = {  # the code: (its words, folded; the lowest and the highest floor). The same sides and floors as evfields._CAMPUS_SIDES
    "TB": (r"т[оө]ле( ?би)?|tole( ?bi)?", 0, 5),
    "AB": (r"абыла[йи]( ?хана?)?|абла[йи]( ?хана?)?|ab[yi]la[yi]( ?khana?)?|abla[yi]( ?khana?)?", 0, 4),
    "PF": (r"панфилова?|panfilova?", 0, 4),
    "KB": (r"[кқ]азыбек( ?би)?|[kq]azybek( ?bi)?", 1, 4),
}
WING_WORD = r"^(?:крыло|корпус|улица|wing|side|street) | (?:қанаты|жағы|wing|side|street)$"
WING_OF = {"тб": "TB", "аб": "AB", "пф": "PF", "кб": "KB", "tb": "TB", "ab": "AB", "pf": "PF", "kb": "KB"}
LOOKALIKE = str.maketrans("тбвкапрф", "tbbkappf")  # one Latin letter and one that only looks it
LETTER = r"[a-zа-г]"
SMALL_WORDS = frozenset("до в во к ко на это the a to at on by".split())  # beside a number they don't make it a room
# a follow-up that names nothing of its own ("а во сколько он начинается?", "ол қайда?", "and is it free?"): a whole word of
# the folded question; the facts and the documents are then looked up with the student's turn before it too
FOLLOW = (r"он|она|оно|они|его|е[её]|их|него|не[её]|нему|ней|ним|них|там|туда|тут|оттуда|"
          r"ол|оның|оған|оны|онда|сонда|сол|соның|мұнда|ше|"
          r"it|its|there|they|them")  # anywhere; never "this" ("this year" names its own)
FOLLOW_FIRST = r"а|и|ещ[её]|ал|тағы|and|also|what about|how about"  # only as the first word ("сколько стоит общага и где она": "она")
WHERE = r"где|как|куда|қай\w*|қалай|where\w*|how|find|qay\w*|qai\w*"
CODES = {"ru": {"TB": "ТБ", "AB": "АБ", "PF": "ПФ", "KB": "КБ"}, "kk": {"TB": "ТБ", "AB": "АБ", "PF": "ПФ", "KB": "КБ"},
         "en": {"TB": "TB", "AB": "AB", "PF": "PF", "KB": "KB"}}
STREETS = {"ru": {"TB": "Толе би", "AB": "Абылай хана", "PF": "Панфилова", "KB": "Казыбек би"},
           "kk": {"TB": "Төле би", "AB": "Абылай хан", "PF": "Панфилов", "KB": "Қазыбек би"},
           "en": {"TB": "Tole bi", "AB": "Abylai Khan", "PF": "Panfilov", "KB": "Kazybek bi"}}

# named places a student asks for: a row of campus_places by its code (its room is the admin's), or a room of the plan
PLACES = {
    "library": r"(научн(ая|ую) )?библиотек(а|у|и|е)|(ғылыми )?кітапхана|(scientific )?library|kitaphana|kitapkhana|либа",
    "career": r"карьерн(ый|ого) центр(а)?|центр карьеры|мансап орталығы|career cent(er|re)",
    "students": r"дмп|dmp|департамент молодежной политики|жастар саясаты департаменті|department of youth policy|youth policy",
    "kunaev": r"(аудитория |зал )?(кунаева?|қонаев)( холл| аудиториясы)?|kunae?y?e?v( hall| auditorium)?",
    "farabi": r"(аль|ал|әл) ?фараби( холл?| зал| холы)?|al ?farabi( hall)?",
    "gamedev": r"(лаборатория )?(геймдев|gamedev)( lab| зертханасы)?|лаба геймдева",
    "honeywell": r"(лаборатория )?(honeywell|хоневелл|ханивелл)( lab| зертханасы)?",
    "rector": r"ректор(а|ат)?|rector(s office)?|ректор кабинеті",
    "legal": r"юридический (департамент|отдел)|юристы|заң департаменті|legal( department)?",
    "accounting": r"бухгалтери(я|ю|и)|accounting",
    "security": r"(служба безопасности|охрана)|қауіпсіздік қызметі|security",
}
PLAN_ROOMS = {  # rooms the plan names (web lib/map.ts SPOTS) and campus_places does not
    "libCulture": (r"библиотека культуры|мәдениет кітапханасы|library of culture", "164"),
    "libSocial": (r"социальная библиотека|әлеуметтік кітапхана|social library", "161"),
    "press": (r"пресс ?центр( абай)?|баспасөз орталығы|(abay )?press cent(er|re)", "726"),
}
PLAN_NAMES = {"libCulture": {"ru": "Библиотека культуры", "kk": "Мәдениет кітапханасы", "en": "Library of culture"},
              "libSocial": {"ru": "Социальная библиотека", "kk": "Әлеуметтік кітапхана", "en": "Social library"},
              "press": {"ru": "Пресс-центр «Абай»", "kk": "«Абай» баспасөз орталығы", "en": "Abay Press Center"}}
PLACE_NAMES = {  # as the map calls them (web lib/i18n/spots.ts)
    "library": {"ru": "Научная библиотека", "kk": "Ғылыми кітапхана", "en": "The scientific library"},
    "career": {"ru": "Карьерный центр", "kk": "Мансап орталығы", "en": "The Career Center"},
    "students": {"ru": "ДМП", "kk": "Жастар саясаты департаменті (ЖСД)", "en": "DMP"},
    "kunaev": {"ru": "Аудитория Кунаева", "kk": "Қонаев аудиториясы", "en": "Kunaev Hall"},
    "farabi": {"ru": "Аль-Фараби холл", "kk": "Әл-Фараби холы", "en": "Al-Farabi Hall"},
    "gamedev": {"ru": "Лаборатория Gamedev", "kk": "Gamedev зертханасы", "en": "The Gamedev Lab"},
    "honeywell": {"ru": "Лаборатория Honeywell", "kk": "Honeywell зертханасы", "en": "The Honeywell Lab"},
    "rector": {"ru": "Ректор", "kk": "Ректор", "en": "The Rector"},
    "vrScience": {"ru": "Проректор по науке", "kk": "Ғылым жөніндегі проректор", "en": "Vice-Rector for Science"},
    "vrSocial": {"ru": "Проректор по соцвопросам", "kk": "Әлеуметтік мәселелер жөніндегі проректор", "en": "Vice-Rector for Social Affairs"},
    "legal": {"ru": "Юридический департамент", "kk": "Заң департаменті", "en": "The Legal Department"},
    "accounting": {"ru": "Бухгалтерия", "kk": "Бухгалтерия", "en": "Accounting"},
    "security": {"ru": "Служба безопасности", "kk": "Қауіпсіздік қызметі", "en": "Security"},
    "psychologist": {"ru": "Кабинет психолога", "kk": "Психолог кабинеті", "en": "The psychologist's office"},
}
OFF_PLAN = {"63": "lost"}  # a room the plan doesn't number and the Q&A places: its spot
# what the plan and the students' Q&A put in a wing without a room number
HERE = {"KB2": {"ru": "бюро находок (63)", "kk": "жоғалған заттар бөлмесі (63)", "en": "the lost and found (63)"},
        "TB3": {"ru": "медпункт", "kk": "медициналық пункт", "en": "the medical office"},
        "PF2": {"ru": "офис регистратора", "kk": "тіркеуші офисі", "en": "the Registrar's Office"},
        "AB1": {"ru": "коворкинг, вешалки", "kk": "коворкинг, ілгіштер", "en": "a coworking space, coat racks"},
        "PF1": {"ru": "коворкинг, вешалки", "kk": "коворкинг, ілгіштер", "en": "a coworking space, coat racks"},
        "KB1": {"ru": "вешалки", "kk": "ілгіштер", "en": "coat racks"},
        "AB4": {"ru": "коворкинг", "kk": "коворкинг", "en": "a coworking space"}, "PF4": {"ru": "коворкинг", "kk": "коворкинг", "en": "a coworking space"}}
DEAN = r"(мой |мои )?деканат|декан|(менің )?деканатым|(my )?deans? office|(my )?dean|dekanat"
# places without a room number: from the plan's own words (web assets/map/labels.json) or the students' Q&A
# (kbtu-qa: 34, 51, 58, 105, 179, 188, 189, 190); the buttons after each
SPOTS = {
    "lost": (r"(бюро )?наход(ок|ки)|потеряшки|(потерянные|забытые) вещи|жоғалған заттар( бөлмесі)?|lost( and| n)? found( office)?", {
        "ru": "Бюро находок: кабинет 63, КБ2. Поднимись по лестнице напротив Halyk Co-working.\nНа плане номера 63 нет, поэтому кнопка ведёт к крылу.",
        "kk": "Жоғалған заттар бөлмесі: 63-кабинет, КБ2. Halyk Co-working қарсысындағы баспалдақпен көтеріл.\nЖоспарда 63 нөмірі жоқ, сондықтан батырма қанатқа апарады.",
        "en": "Lost and found: room 63, KB2. Take the stairs opposite Halyk Co-working.\nThe plan has no number 63, so the button opens the wing."}, ("KB2",)),
    "canteen": (r"столов(ая|ую|ой|ка|ку)|асхана|canteen|cafeteria|dining( hall)?|ashana|askhana|столовка", {
        "ru": "Столовая на 0 этаже, в самом центре, под Залом Независимости. Иди на запах.",
        "kk": "Асхана 0-қабатта, дәл ортада, Тәуелсіздік залының астында. Иісінен табасың.",
        "en": "The canteen is on floor 0, right in the middle, under Independence Hall. Follow the smell."}, ("canteen",)),
    "halyk": (r"(халык|halyk)( ?ко ?воркинг| co ?working)?|(ко ?воркинг|co ?working) (халык|halyk)", {
        "ru": "Halyk Co-working на 1 этаже, в среднем блоке между дворами.",
        "kk": "Halyk Co-working 1-қабатта, екі ауланың арасындағы ортаңғы блокта.",
        "en": "Halyk Co-working is on floor 1, in the middle block between the yards."}, ("halyk co-working",)),
    "cowork": (r"ко ?воркинг(и|ы|ов|а)?|co ?working(s)?|коворк|оқитын жер|где (можно )?(позаниматься|поучиться|посидеть)", {
        "ru": "Коворкингов хватает:\nHalyk Co-working: 1 этаж, средний блок\nКоворкинг № 2: 2 этаж, рядом с 726\nЕщё АБ1, АБ4, ПФ1, ПФ4 и КБ0",
        "kk": "Коворкинг жеткілікті:\nHalyk Co-working: 1-қабат, ортаңғы блок\n№ 2 коворкинг: 2-қабат, 726-ның қасында\nТағы АБ1, АБ4, ПФ1, ПФ4 және КБ0",
        "en": "Plenty of coworking spaces:\nHalyk Co-working: floor 1, the middle block\nCo-working #2: floor 2, by 726\nAlso AB1, AB4, PF1, PF4 and KB0"},
        ("halyk co-working", "726", "AB1")),
    "indep": (r"(зал|холл) независимости|тәуелсіздік залы|independence( hall)?|независимости", {
        "ru": "Зал Независимости на 2 этаже, в центре корпуса.",
        "kk": "Тәуелсіздік залы 2-қабатта, ғимараттың ортасында.",
        "en": "Independence Hall is on floor 2, in the centre of the building."}, ("independence hall",)),
    "racks": (r"гардероб(ная|ную|ы)?|вешалк(а|и|у)|раздевалка|раздеться|куртку оставить|оставить куртку|киім ілгіш|ілгіш(тер)?|гардеробная|wardrobe|cloakroom|coat ?racks?|coat check", {
        "ru": "Вешалки на 1 этаже: у Halyk Co-working со стороны Казыбек би, а ещё в АБ1, ПФ1 и КБ1.",
        "kk": "Ілгіштер 1-қабатта: Halyk Co-working қасында, Қазыбек би жағында, тағы АБ1, ПФ1 және КБ1-де.",
        "en": "Coat racks are on floor 1: by Halyk Co-working on the Kazybek bi side, and in AB1, PF1 and KB1."}, ("AB1", "PF1", "KB1")),
    "medic": (r"мед ?пункт(а)?|медик|врач|мед ?кабинет|медпункт|медициналық (пункт|орталық)|дәрігер|medical( cent(er|re)| room| office)?|nurse|doctor|first aid", {
        "ru": "Медпункт в ТБ3: крыло Толе би, 3 этаж.\nС 9:00 до 18:00, перерыв с 13:00 до 14:00. Если срочно, звони 103.",
        "kk": "Медициналық пункт ТБ3-те: Төле би қанаты, 3-қабат.\n9:00-ден 18:00-ге дейін, үзіліс 13:00-14:00. Шұғыл болса, 103-ке қоңырау шал.",
        "en": "The medical office is in TB3: the Tole bi wing, floor 3.\nOpen 9:00 to 18:00, with a break from 13:00 to 14:00. If it's urgent, call 103."}, ("TB3",)),
    "registrar": (r"офис регистратора|регистратор(а)?|регистратура|ор|тіркеуші (офисі|кеңсесі)|registrars?( office)?|office of the registrar", {
        "ru": "Офис регистратора в ПФ2: крыло Панфилова, 2 этаж.",
        "kk": "Тіркеуші офисі ПФ2-де: Панфилов қанаты, 2-қабат.",
        "en": "The Registrar's Office is in PF2: the Panfilov wing, floor 2."}, ("PF2",)),
    "print": (r"принтер|распечатать( документы| документ)?|распечатка|копицентр|где (можно )?распечатать|принтер бар ма|басып шығару|printer|print( documents)?|printing", {
        "ru": "Печатают в библиотеке: 158, крыло АБ, 1 этаж.",
        "kk": "Кітапханада басып шығарады: 158, АБ қанаты, 1-қабат.",
        "en": "You can print in the library: 158, the AB wing, floor 1."}, ("158",)),
    "gym": (r"спорт ?зал|спорткомплекс|физра|физкультура|тренажерка|качалка|фитнес( зал)?|gym|sports? (hall|complex)|жаттығу залы", {
        "ru": "Спорт не в корпусе, а в общежитии: Jastar City, Ислама Каримова, 70. Дорога туда уже разминка.",
        "kk": "Спорт корпуста емес, жатақханада: Jastar City, Ислам Каримов көшесі, 70. Барудың өзі жаттығу.",
        "en": "Sports are at the dormitory, not here: Jastar City, Islam Karimov St 70. Getting there counts as a warm-up."}, ()),
    "cafe": (r"кафе|кофейн(я|и|ю)|кофе|буфет(ы|а)?|попить кофе|купить кофе|cafe|coffee( shop)?|кофехана", {
        "ru": "Кофейни на моём плане не подписаны, а выдумывать не буду. Точно знаю столовую: 0 этаж, центр.",
        "kk": "Кофеханалар менің жоспарымда белгіленбеген, ойдан шығармаймын. Анық білетінім асхана: 0-қабат, орта.",
        "en": "Coffee spots aren't marked on my plan, and I won't make one up. The canteen I do know: floor 0, the centre."}, ("canteen",)),
}

# ------------------------------------------------------------ the building, said in a line
SAID = {
    "ru": {"wing": ("{c}{f}: крыло {s}, {f} этаж.", "{c}{f} значит {s}, {f} этаж.", "Расшифровываю: {c}{f} это сторона {s}, {f} этаж."),
           "side": "{c}: крыло со стороны {s}, этажи с {lo} по {hi}.\nЦифра после кода это этаж: {c}{one} значит {one} этаж.",
           "no_floor": "{c}{f}? Так высоко мы не строили: в {c} этажи с {lo} по {hi}.",
           "kb0": "КБ0: 0 этаж со стороны Казыбек би, там есть коворкинг.",
           "here": "Там {x}.", "eg": "Например, {x}.",
           "room": ("{r}: {f} этаж, {w}.", "{r} на {f} этаже, {w}.", "Нашёл {r}: {f} этаж, {w}."),
           "place": ("{n}: {r}, {f} этаж, {w}.", "{n} в {r}: {f} этаж, {w}."),
           "in": "крыло {c} ({s})", "corner": "между {a} и {b}", "mid": "средний блок между дворами",
           "dean0": "Твою школу я не вижу. Выбери её в настройках, и найду деканат.", "dean": "Деканат {n}", "also": "Ещё {r}: {f} этаж, {w}.", "admin": "Это зона администрации."},
    "kk": {"wing": ("{c}{f}: {s} қанаты, {f}-қабат.", "{c}{f} дегеніміз {s} жағы, {f}-қабат.", "Шифрді ашамын: {c}{f} бұл {s} қанаты, {f}-қабат."),
           "side": "{c}: {s} жағындағы қанат, {lo}-қабаттан {hi}-қабатқа дейін.\nКодтан кейінгі сан қабатты білдіреді: {c}{one} бұл {one}-қабат.",
           "no_floor": "{c}{f}? Біз ондай биік салған жоқпыз: {c} қанатында {lo}-қабаттан {hi}-қабатқа дейін.",
           "kb0": "КБ0: Қазыбек би жағындағы 0-қабат, сонда коворкинг бар.",
           "here": "Сонда: {x}.", "eg": "Мысалы, {x}.",
           "room": ("{r}: {f}-қабат, {w}.", "{r} {f}-қабатта, {w}.", "Таптым, {r}: {f}-қабат, {w}."),
           "place": ("{n}: {r}, {f}-қабат, {w}.", "{n}, {r}-бөлме: {f}-қабат, {w}."),
           "in": "{c} қанаты ({s})", "corner": "{a} мен {b} арасында", "mid": "екі ауланың арасындағы ортаңғы блок",
           "dean0": "Мектебіңді көріп тұрған жоқпын. Баптаулардан таңдасаң, деканатты табамын.", "dean": "{n} деканаты", "also": "Тағы {r}: {f}-қабат, {w}.", "admin": "Бұл әкімшілік аймағы."},
    "en": {"wing": ("{c}{f}: the {s} wing, floor {f}.", "{c}{f} means the {s} side, floor {f}.", "Decoding: {c}{f} is the {s} wing, floor {f}."),
           "side": "{c}: the wing on the {s} side, floors {lo} to {hi}.\nThe digit after the code is the floor: {c}{one} is floor {one}.",
           "no_floor": "{c}{f}? We never built that high: {c} has floors {lo} to {hi}.",
           "kb0": "KB0: floor 0 on the Kazybek bi side, there's a coworking space there.",
           "here": "There: {x}.", "eg": "For example, {x}.",
           "room": ("{r}: floor {f}, {w}.", "{r} is on floor {f}, {w}.", "Found {r}: floor {f}, {w}."),
           "place": ("{n}: {r}, floor {f}, {w}.", "{n} is in {r}: floor {f}, {w}."),
           "in": "the {c} wing ({s})", "corner": "between {a} and {b}", "mid": "the middle block between the yards",
           "dean0": "I can't see your school. Pick it in Settings and I'll find the dean's office.", "dean": "The {n} dean's office", "also": "Also {r}: floor {f}, {w}.", "admin": "That is the administration area."},
}
# the way in, by the doors, their floors and hours on the route plan (map_graph.json): Abylai Khan's door is an emergency exit,
# Kazybek bi's opens onto floor 0. From Tole bi one walks to Abylai Khan's wing on floor 0 or floor 3 alone, to Panfilov's
# along floor 1 (the owner, Dec 25; test_assistant_quick checks it on the graph): "over" is the way to the first by the floor asked for
WAY = {
    "ru": {"TB": "Вход с Толе би", "AB": "Вход с Толе би (дверь на Абылай хана только запасная)", "PF": "Вход с Панфилова (будни до 18:00)",
           "KB": "Вход с Казыбек би на 0 этаже (будни до 21:00, суббота до 14:00)", "late": " В другое время с Толе би (будни до 22:00, суббота до 20:00).",
           "over": {None: ". До крыла идут по 0 или по 3 этажу: на 1 и 2 прохода нет.", 0: ". Спустись на 0 этаж и иди по нему до крыла.",
                  1: ". Спустись на 0 этаж, дойди по нему до крыла и поднимись на 1 этаж.",
                  2: ". По 2 этажу туда не пройти: поднимись на 3 этаж, дойди до крыла и спустись на 2. Или низом: по 0 этажу до крыла и наверх.",
                  3: ". Поднимись на 3 этаж и иди по нему до крыла.", 4: ". Поднимись на 3 этаж, дойди до крыла, потом ещё на этаж выше."},
           "pf_late": " В другое время с Толе би: по 1 этажу до крыла.",
           "down": ", потом вниз на 0 этаж.", "up": ", потом наверх на {f} этаж.", "sunday": "Сегодня воскресенье: корпус закрыт, кроме дней экзаменов."},
    "kk": {"TB": "Төле би жақтан кір", "AB": "Төле би жақтан кір (Абылай хан жағындағы есік тек төтенше жағдайда ашылады)", "PF": "Панфилов жақтан кір (жұмыс күндері 18:00-ге дейін)",
           "KB": "Қазыбек би жақтағы есік 0-қабатта (жұмыс күндері 21:00-ге, сенбіде 14:00-ге дейін)", "late": " Басқа уақытта Төле биден кір (жұмыс күндері 22:00-ге, сенбіде 20:00-ге дейін).",
           "over": {None: ". Қанатқа 0 не 3-қабатпен барады: 1 мен 2-қабатта өтетін жол жоқ.", 0: ". 0-қабатқа түсіп, қанатқа дейін сонымен жүр.",
                  1: ". 0-қабатқа түсіп, қанатқа дейін бар да, 1-қабатқа көтеріл.",
                  2: ". 2-қабатпен өте алмайсың: 3-қабатқа көтеріліп, қанатқа дейін бар да, 2-қабатқа түс. Не төменмен: 0-қабатпен қанатқа дейін, сосын жоғары.",
                  3: ". 3-қабатқа көтеріліп, қанатқа дейін сонымен жүр.", 4: ". 3-қабатқа көтеріліп, қанатқа дейін бар, сосын тағы бір қабат жоғары."},
           "pf_late": " Басқа уақытта Төле биден: 1-қабатпен қанатқа дейін.",
           "down": ", сосын 0-қабатқа түс.", "up": ", сосын {f}-қабатқа көтеріл.", "sunday": "Бүгін жексенбі: емтихан күндерінен басқа жексенбіде корпус жабық."},
    "en": {"TB": "Come in from Tole bi", "AB": "Come in from Tole bi (the Abylai Khan door is for emergencies)", "PF": "Come in from Panfilov (weekdays till 18:00)",
           "KB": "Come in from Kazybek bi, that door is on floor 0 (weekdays till 21:00, Saturday till 14:00)", "late": " At other times, from Tole bi (weekdays till 22:00, Saturday till 20:00).",
           "over": {None: ". You get to the wing on floor 0 or floor 3: floors 1 and 2 have no way through.", 0: ". Go down to floor 0 and follow it to the wing.",
                  1: ". Go down to floor 0, follow it to the wing and go up to floor 1.",
                  2: ". Floor 2 has no way through: go up to floor 3, cross to the wing and come down to 2. Or take floor 0 to the wing and go up.",
                  3: ". Go up to floor 3 and follow it to the wing.", 4: ". Go up to floor 3, cross to the wing, then one floor up."},
           "pf_late": " At other times, from Tole bi: along floor 1 to the wing.",
           "down": ", then down to floor 0.", "up": ", then up to floor {f}.", "sunday": "It's Sunday: the building is closed, except on exam days."},
}
DOOR_FLOOR = {"TB": 1, "AB": 1, "PF": 1, "KB": 0}

# ------------------------------------------------------------ small talk: never the same line twice in a conversation
LINES = {
    "hello": {
        "ru": ("Привет, [NAME]! Кабинет, событие, дедлайн: с чего начнём?", "О, [NAME]! Я как раз скучал по вопросам.", "Салют, [NAME]. Кампус знаю наизусть, можешь проверить.",
               "Привет-привет. Кофе был? Тогда поехали.", "Хей, [NAME]! Я тут и не сплю, в отличие от последней парты.", "Йо! Спрашивай, пока перемена не кончилась.",
               "Приветствую, [NAME]. Очередей у меня нет, проходи.", "Привет! Сегодня отвечаю быстрее, чем лифт едет на пятый."),
        "kk": ("Сәлем, [NAME]! Кабинет, іс-шара, дедлайн: неден бастаймыз?", "О, [NAME]! Сұрақтарды сағынып отыр едім.", "Сәлем, [NAME]. Кампусты жатқа білемін, тексеріп көр.",
               "Сәлем-сәлем. Кофе іштің бе? Онда кеттік.", "Хей, [NAME]! Мен осындамын, соңғы партадағылардай ұйықтап отырған жоқпын.", "Сәлем! Үзіліс біткенше сұрап қал.",
               "Қош келдің, [NAME]. Менде кезек жоқ, өте бер.", "Сәлем! Бүгін бесінші қабатқа шыққан лифттен жылдам жауап беремін."),
        "en": ("Hi, [NAME]! A room, an event, a deadline: where do we start?", "Oh, [NAME]! I was just missing questions.", "Hey, [NAME]. I know the campus by heart, try me.",
               "Hello hello. Had your coffee? Then let's go.", "Hey, [NAME]! I'm here and awake, unlike the back row.", "Yo! Ask away before the break ends.",
               "Welcome, [NAME]. No queue here, come right in.", "Hi! Today I answer faster than the lift gets to five.")},
    "how": {
        "ru": ("Отлично: ни одной пары и ни одного дедлайна.", "Держусь. Сессию мне сдавать не надо, и это заметно.", "Бодро! Считаю кабинеты вместо овец.",
               "Лучше, чем вайфай в час пик. У тебя как?", "Работаю без перерыва и без стипендии. Но не жалуюсь.", "Нормально: в серверной прохладно, вопросы тёплые."),
        "kk": ("Тамаша: бірде-бір сабағым жоқ, кесте болса бар.", "Шыдап жүрмін. Маған сессия тапсырудың керегі жоқ, байқалып тұр.", "Сергекпін! Қой орнына кабинет санап отырмын.",
               "Қарбалас кездегі вайфайдан жақсы. Өзің қалайсың?", "Үзіліссіз, стипендиясыз жұмыс істеймін. Бірақ шағымданбаймын.", "Жақсы: серверде салқын, сұрақтар жылы."),
        "en": ("Great: no classes, and full access to the timetable.", "Holding up. I don't sit exams, and it shows.", "Lively! Counting rooms instead of sheep.",
               "Better than the wifi at rush hour. You?", "Working with no breaks and no stipend. Not complaining.", "Fine: the server room is cool, the questions are warm.")},
    "thanks": {
        "ru": ("Обращайся. Я всё равно никуда не ухожу.", "Всегда пожалуйста. Зачётку не принимаю.", "Рад помочь. Беги, а то опоздаешь.", "На здоровье!",
               "Записал себе в карму плюс один.", "Пустяки, [NAME].", "Для этого я тут и живу.", "Взаимно: с тобой легко."),
        "kk": ("Оқасы жоқ. Мен бәрібір ешқайда кетпеймін.", "Әрқашан дайынмын. Сынақ кітапшасын алмаймын.", "Көмектескеніме қуаныштымын. Кешікпей жүр!", "Арзымайды!",
               "Кармама плюс бір деп жазып қойдым.", "Түк емес, [NAME].", "Мен сол үшін осында тұрамын.", "Өзіңе де: сенімен оңай."),
        "en": ("Anytime. I'm not going anywhere.", "You're welcome. No record book needed.", "Glad to help. Run, or you'll be late.", "My pleasure!",
               "Plus one to my karma, noted.", "It's nothing, [NAME].", "That's what I live here for.", "Likewise: you're easy to talk to.")},
    "bye": {
        "ru": ("Пока, [NAME]! Свет выключу сам.", "До связи. Пусть лифт приедет сразу.", "Увидимся. Я буду ровно там же, в углу экрана.", "Пока! Зарядку не забудь."),
        "kk": ("Сау бол, [NAME]! Жарықты өзім сөндіремін.", "Кездескенше. Лифт бірден келсін.", "Көріскенше. Мен дәл осы жерде, экранның бұрышында боламын.", "Сау бол! Қуаттағышыңды ұмытпа."),
        "en": ("Bye, [NAME]! I'll get the lights.", "Later. May the lift come at once.", "See you. I'll be right here, in the corner of the screen.", "Bye! Don't forget your charger.")},
    "ok": {
        "ru": ("Вот и славно.", "Договорились.", "Отлично. Я рядом, если что.", "Принято.", "Супер, одной загадкой меньше.", "Идём дальше."),
        "kk": ("Міне, керемет.", "Келістік.", "Тамаша. Керек болсам, осындамын.", "Қабылданды.", "Супер, бір жұмбақ кеміді.", "Әрі қарай кеттік."),
        "en": ("Lovely.", "Deal.", "Great. I'm around if needed.", "Noted.", "One mystery fewer.", "Onwards.")},
    "who": {
        "ru": ("Я KRI, живу в KBTU App. Знаю кабинеты, события, клубы и твоё расписание. Пары за тебя не отсижу, увы.", "KRI. Не человек, но дорогу до 305 найду быстрее многих.",
               "KRI, помощник этого приложения. Программа с характером и картой кампуса в голове.", "KRI. В расписании меня нет, но я всегда на месте."),
        "kk": ("Мен KRI, KBTU App ішінде тұрамын. Кабинеттерді, іс-шараларды, клубтарды және сенің кестеңді білемін. Сабаққа сенің орныңа отыра алмаймын, өкінішті.", "KRI. Адам емеспін, бірақ 305-ке жолды көбінен тез табамын.",
               "KRI, осы қосымшаның көмекшісі. Мінезі бар, басында кампус картасы бар бағдарлама.", "KRI. Кестеде мен жоқпын, бірақ әрқашан орнымдамын."),
        "en": ("I'm KRI, I live in KBTU App. I know the rooms, events, clubs and your timetable. Can't sit your classes for you, sadly.", "KRI. Not a human, but I'll find 305 faster than most of them.",
               "KRI, this app's assistant. Software with a temper and a campus map in its head.", "KRI. I'm not on the timetable, but I'm always in.")},
    "can": {
        "ru": ("Найду кабинет, скажу следующую пару, подберу событие или клуб, пороюсь в правилах вуза.\nПопробуй: «где 305?» или «что сегодня вечером?»", "Три таланта: карта, афиша, документы. Четвёртый, скромность, в разработке."),
        "kk": ("Кабинетті табамын, келесі сабақты айтамын, іс-шара не клуб таңдаймын, университет ережелерін ақтарамын.\nБайқап көр: «305 қайда?» немесе «бүгін кешке не бар?»", "Үш талантым бар: карта, афиша, құжаттар. Төртіншісі, қарапайымдылық, әзірленіп жатыр."),
        "en": ("I find rooms, tell you the next class, pick an event or a club, and dig through the university's rules.\nTry “where is 305?” or “what's on tonight?”", "Three talents: the map, the events, the documents. The fourth, modesty, is in development.")},
    "name": {
        "ru": ("Тебя зовут [NAME]. Такое не забывают.", "[NAME]. И тебе идёт.", "Ты [NAME]. Следующий вопрос посложнее, пожалуйста.", "[NAME], записано крупными буквами."),
        "kk": ("Сенің атың [NAME]. Мұндайды ұмытпайды.", "[NAME]. Саған жарасады.", "Сен [NAME]. Келесі сұрақ қиындау болсын.", "[NAME], ірі әріппен жазып қойғанмын."),
        "en": ("You're [NAME]. Hard to forget.", "[NAME]. It suits you.", "[NAME]. A harder one next, please.", "[NAME], written down in capital letters.")},
    "contacts": {
        "ru": ("ID, почту и телефон я намеренно не вижу. Они у тебя в профиле.",), "kk": ("ID, пошта және телефонды әдейі көрмеймін. Олар профиліңде.",),
        "en": ("I'm kept away from your ID, mail and phone on purpose. They're in your profile.",)},
    "rude": {
        "ru": ("Бывает. Зато я знаю, где столовая, а это уже полдела.", "Принято. Давай реванш: спроси меня про любой кабинет.", "Сурово, но я рос в деканате, меня этим не взять.",
               "Обижаться не умею, не завезли. Что искали?", "Хорошо, минус балл мне за поведение. Теперь по делу?", "Критика записана. Где-то между расписанием и меню.",
               "Эмоции понял, вопрос нет. Попробуй ещё раз, я потерплю.", "Ладно, один-ноль. Мой ход: чем займёмся?"),
        "kk": ("Болады ондай. Есесіне асхананың қайда екенін білемін, бұл да жарты іс.", "Қабылданды. Реванш болсын: кез келген кабинетті сұра.", "Қатал екен, бірақ мен деканатта өстім, бұған үйренгенмін.",
               "Ренжуді білмеймін, ондай функция жоқ. Не іздедің?", "Жарайды, тәртібіме минус бір балл. Енді іске көшеміз бе?", "Сын жазып алынды. Кесте мен ас мәзірінің арасына.",
               "Көңіл күйіңді түсіндім, бірақ сұрағыңды түсінбедім. Тағы бір рет байқап көр, шыдаймын.", "Мейлі, бір-нөл. Менің жүрісім: немен айналысамыз?"),
        "en": ("Fair. I do know where the canteen is though, and that's half the job.", "Noted. Rematch: ask me about any room.", "Harsh, but I grew up in a dean's office. It takes more than that.",
               "Taking offence wasn't in my build. What were you looking for?", "Fine, minus one for behaviour. Now, business?", "Criticism filed, somewhere between the timetable and the menu.",
               "Got the emotion, missed the question. Try again, I can take it.", "All right, one-nil. My move: what are we doing?")},
}
MINE = {
    "ru": {"me": "Ты [NAME]", "year": "{n} курс", "clubs": "Твои клубы: [CLUBS].", "clubs0": "Пока ни одного клуба. Исправим? Все они на вкладке «Клубы».", "tickets": "Впереди у тебя:\n[TICKETS]",
           "tickets0": "Билетов впереди нет. Афиша скучает.", "badges": "Твои награды: [BADGES].", "badges0": "Наград пока нет. Первая обычно приходит за походы на события.",
           "none": "пока ничего", "more": "и ещё {n}", "knows": "Клубы, билеты и награды тоже знаю, спроси."},
    "kk": {"me": "Сен [NAME]", "year": "{n}-курс", "clubs": "Сенің клубтарың: [CLUBS].", "clubs0": "Әзірге бірде-бір клуб жоқ. Түзетеміз бе? Бәрі «Клубтар» бөлімінде.", "tickets": "Алда сені күтеді:\n[TICKETS]",
           "tickets0": "Алда билет жоқ. Афиша сені сағынды.", "badges": "Сенің марапаттарың: [BADGES].", "badges0": "Әзірге марапат жоқ. Алғашқысы әдетте іс-шараларға барғанға беріледі.",
           "none": "әзірге ештеңе", "more": "тағы {n}", "knows": "Клубтарың, билеттерің мен марапаттарыңды да білемін, сұра."},
    "en": {"me": "You're [NAME]", "year": "year {n}", "clubs": "Your clubs: [CLUBS].", "clubs0": "No clubs yet. Shall we fix that? They're all in the Clubs tab.", "tickets": "Coming up for you:\n[TICKETS]",
           "tickets0": "No tickets ahead. The events page misses you.", "badges": "Your awards: [BADGES].", "badges0": "No awards yet. The first one usually comes from going to events.",
           "none": "nothing yet", "more": "and {n} more", "knows": "I know your clubs, tickets and awards too, just ask."},
}
# between terms: [CLASSES]. *_on: it has begun; *_till: no next term's classes to name
CLASSES = {
    "ru": {"on": "{day}, {date}:", "free": "{day}, {date}: пар нет.", "other": "{day}, {date}: расписания того семестра в приложении ещё нет.", "none": "Пар сейчас нет: {}.", "exams": "сессия с {a} до {b}", "exams_on": "сессия до {b}", "break": "каникулы с {a}", "break_on": "каникулы",
           "break_till": "каникулы с {a} до {b}", "break_on_till": "каникулы до {b}", "study": "пары с {a}", "days": "пн вт ср чт пт сб вс",
           "first": "Первая пара: {day}, {date}, {begins}, {subject}", "room": ", кабинет {}", "unknown": "Расписания нового семестра в приложении ещё нет."},
    "kk": {"on": "{day}, {date}:", "free": "{day}, {date}: сабақ жоқ.", "other": "{day}, {date}: ол семестрдің кестесі қосымшада әлі жоқ.", "none": "Қазір сабақ жоқ: {}.", "exams": "сессия {a} күнінен {b} күніне дейін", "exams_on": "сессия {b} күніне дейін", "break": "каникул {a} күнінен", "break_on": "каникул",
           "break_till": "каникул {a} күнінен {b} күніне дейін", "break_on_till": "каникул {b} күніне дейін", "study": "сабақтар {a} күнінен", "days": "дс сс ср бс жм сб жс",
           "first": "Бірінші сабақ: {day}, {date}, {begins}, {subject}", "room": ", {} кабинеті", "unknown": "Жаңа семестрдің кестесі қосымшада әлі жоқ."},
    "en": {"on": "{day}, {date}:", "free": "{day}, {date}: no classes.", "other": "{day}, {date}: that term's timetable isn't in the app yet.", "none": "No classes now: {}.", "exams": "exams from {a} to {b}", "exams_on": "exams until {b}", "break": "the break from {a}", "break_on": "it's the break",
           "break_till": "the break from {a} to {b}", "break_on_till": "the break until {b}", "study": "classes from {a}", "days": "Mon Tue Wed Thu Fri Sat Sun",
           "first": "First class: {day}, {date}, {begins}, {subject}", "room": ", room {}", "unknown": "The new term's timetable isn't in the app yet."},
}
