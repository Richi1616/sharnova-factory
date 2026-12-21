"""Проверка текстов перед отправкой: без обещаний результата и сроков, без запрещённых слов и цен.

Одинаковый файл лежит в Радаре и в Контент-заводе. Список шаблонов — по правилам Светланы:
эффект описывается только как постепенный, накопительный, притягивающий.
"""
import re

GUARD_RULES = """ПРАВИЛА БЕЗОПАСНЫХ ФОРМУЛИРОВОК (обязательно):
- Никаких обещаний результата и сроков: нельзя «результат за сутки», «через 24 часа ответит материально», «за неделю придут деньги», «гарантированно», «100%», «точно сработает», «мгновенно», «навсегда».
- Никаких запугиваний и катастроф: нельзя «как уцелеть и разбогатеть», «теряются финансы», «лишает вас денег», «блокирует ваши деньги», «трамплин к богатству».
- Эффект описывай как постепенный, накопительный, притягивающий: «со временем поддерживает», «помогает постепенно», «создаёт условия».
- Без цен консультаций и разборов, без сумм в рублях и долларах.
- Слово «деньги» в публичных текстах не используем ни в какой форме (деньги, денег, денежный): вместо него «благополучие», «процветание», «финансовое благополучие», «финансовый поток».
- Стаж и годы практики не упоминаем вообще: ни «с 2013 года», ни «N лет опыта», ни «многолетний опыт».
- Автор — женщина: от первого лица только женский род («думала», «видела», «поняла»).
- Имя и фамилию автора не пишем нигде (ни «Светлана», ни фамилию), название бренда SHARNOVA и хештег #SHARNOVA тоже не пишем: текст безличный, о себе — «мастер-практик» или через @sekret_bazi.
- Запрещённые слова: курс, урок, обучение, школа, ученики, учитель, преподаватель, куратор, гарантия. Разрешено: практикум, авторские материалы, разбор, персональный помощник.
"""

_RESULT = r"(результат|измен|увидит|увидите|получит|получите|придут|придёт|ответит|деньг|богат|доход|прибыл|исполн|сработа|притян|поток|удач)"
_TIME = (r"(за\s+(одни\s+)?сутки|за\s+\d+\s*(час|сут|дн|ден|недел|минут|месяц)\w*|"
         r"через\s+(\d+\s*(час|сут|дн|ден|недел|минут|месяц)\w*|сутки|неделю|месяц|день)|"
         r"в\s+течение\s+(\d+\s*)?(час|сут|дн|недел)\w*|уже\s+(завтра|сегодня|утром)|в\s+тот\s+же\s+день)")

MONEY_RULE = "слово «деньги»"
NAME_RULE = "имя автора"
BRAND_RULE = "название бренда"
GENDER_RULE = "мужской род от первого лица"
_ADV = r"(?:уже|долго|тоже|часто|раньше|не|всегда|когда-то|давно|сначала|только|лично|честно|сразу|впервые|никогда|снова|ещё|тогда)"
_MASC_RX = re.compile(r"\b(я)((?:\s+" + _ADV + r")*)\s+([а-яё]+(?:ал|ял|ил|ел|ыл|ул|ёл))\b(?!\s*-)", re.I)
# существительные на -ал/-ил/-ел, которые не глаголы: «я материал не нашла»
_NOT_VERBS = {"материал", "канал", "сериал", "финал", "сигнал", "журнал", "идеал", "капитал", "ритуал", "интервал",
              "персонал", "потенциал", "арсенал", "металл", "фестиваль", "бокал", "зал", "вокал", "портал", "минерал",
              "генерал", "профиль", "стиль", "автомобиль", "крокодил", "уровень", "отдел", "предел", "раздел", "пробел",
              "хмель", "дизель", "тоннель", "отель", "модель", "цель", "апрель", "ангел", "пепел", "котел", "котёл",
              "орёл", "осёл", "стул", "аул", "гул", "мул", "пыл", "тыл", "ил"}
_BRAND_RX = re.compile(r"(?<![@\w.])#?sharnova(?![\w.]*\.\w)\w*", re.I)
_NAME_RX = re.compile(r"\b(Светлан[аыеуо]й?|Шарнов(а|ой|у|ою|ым|ых|е)?)\b", re.I)

PATTERNS = [
    ("срок результата", re.compile(rf"[^.!?\n]*{_TIME}[^.!?\n]*", re.I), re.compile(_RESULT, re.I)),
    ("гарантия", re.compile(r"гарант\w*", re.I), None),
    ("100%", re.compile(r"\b100\s*%", re.I), None),
    ("мгновенный эффект", re.compile(r"\b(мгновенн|моментальн)\w*", re.I), None),
    ("обещание «точно»", re.compile(r"\b(точно|обязательно|непременно)\s+(сработа|придут|придёт|получите|увидите|разбогате|изменит|притянет)\w*", re.I), None),
    ("«навсегда»", re.compile(r"навсегда\s+(избав|решит|измен|забуд)\w*", re.I), None),
    ("разбогатеть", re.compile(r"разбогате\w*", re.I), None),
    ("уцелеть", re.compile(r"уцелет\w*|выжить\s+в\s+20\d\d", re.I), None),
    ("трамплин", re.compile(r"трамплин\w*", re.I), None),
    ("запугивание деньгами", re.compile(r"(теря\w*|потеря\w*|утека\w*|уход\w*)\s+(ваши\s+|все\s+)?(финанс|деньг|денег|доход)\w*", re.I), None),
    ("запугивание деньгами", re.compile(r"(лишает|лишит|блокирует|блокирую\w*|крад\w*|ворует|сжигает)\s+(вас\s+|ваши\s+|ваш\s+)?(финанс|денеж|деньг|денег|доход|поток)\w*", re.I), None),
    ("«ответит материально»", re.compile(r"ответит\s+материальн\w*", re.I), None),
    ("запрещённое слово", re.compile(r"\b(курс(?!ор)\w*|урок\w*|обучени\w*|обучать|обучу|школ[аыуеой]\w*|ученик\w*|учител\w*|преподавател\w*|куратор\w*)", re.I), None),
    ("стаж", re.compile(r"(практик\w*|работаю|занимаюсь|консультирую|опыт\w*|мастер\w*)[^.!?\n|]{0,40}?\bс\s+(?:19|20)\d\d\s*(?:года|г\.)"
                        r"|\b\d+\s*\+?\s*(?:лет|года|год)\s+(?:практик|опыт|работ|стаж)\w*"
                        r"|\b(?:более|свыше|уже\s+более|уже\s+свыше)\s+\d+\s+лет\b"
                        r"|\bмноголетн\w*\s+(?:опыт|практик)\w*|\b\d+[-‑]?\s*летн\w*\s+(?:опыт|практик|стаж)\w*|\bстаж\w*", re.I), None),
    (NAME_RULE, _NAME_RX, None),
    (BRAND_RULE, _BRAND_RX, None),
    (GENDER_RULE, _MASC_RX, None),
    (MONEY_RULE, re.compile(r"\b(деньг\w*|денег|денежн\w*)", re.I), None),
    ("цена", re.compile(r"\d[\d\s]*\s*(₽|руб\w*|\$|usd|долл\w*)|(цена|стоимость)\s+(консультац|разбор|сесси)\w*", re.I), None),
]


def find_violations(text: str, include_money: bool = True) -> list[str]:
    """Список нарушений в тексте: «тип: фраза»."""
    found: list[str] = []
    if not text:
        return found
    for name, rx, need in PATTERNS:
        if name in (MONEY_RULE, NAME_RULE, BRAND_RULE, GENDER_RULE) and not include_money:
            continue
        for m in rx.finditer(text):
            frag = m.group(0).strip()
            if name == GENDER_RULE and m.group(3).lower() in _NOT_VERBS:
                continue
            if need is not None and not need.search(frag):
                continue
            item = f"{name}: {frag[:80]}"
            if item not in found:
                found.append(item)
    return found


def _sentence_bad(sentence: str) -> bool:
    # слово «деньги» не повод удалять предложение: его заменяет replace_money
    return bool(find_violations(sentence, include_money=False))


_MONEY_FORMS = {"деньги": "благополучие", "денег": "благополучия", "деньгам": "благополучию",
                "деньгами": "благополучием", "деньгах": "благополучии", "деньгу": "благополучие"}


# устойчивые названия: дословная замена звучала бы неестественно
_MONEY_SPECIAL = [
    (r"\bденежн\w*\s+(дерев\w*)", lambda m: m.group(1) + " благополучия"),
    (r"\bденежн(\w*)(\s+жаб\w*)", lambda m: "трёхлап" + m.group(1) + m.group(2)),
]


def _keep_case(src: str, dst: str) -> str:
    if src.isupper() and len(src) > 1:
        return dst.upper()
    if src[:1].isupper():
        return dst[:1].upper() + dst[1:]
    return dst


# «деньги» — только множественное число, «благополучие» — единственное: правим соседние слова
_PRON = {"ваши": "ваше", "наши": "наше", "мои": "моё", "твои": "твоё", "свои": "своё", "эти": "это",
         "все": "всё", "те": "то", "их": "их", "какие": "какое", "такие": "такое", "большие": "большое"}
# глаголы без дополнения, которые встречаются перед подлежащим: «куда ушли деньги»
_PAST_BEFORE = {"ушли", "пришли", "утекли", "пропали", "исчезли", "были", "появились", "закончились",
                "кончились", "уходили", "приходили"}
_VERB_SPECIAL = {"идут": "идёт", "придут": "придёт", "уйдут": "уйдёт", "будут": "будет", "текут": "течёт",
                 "утекут": "утечёт", "потекут": "потечёт", "могут": "может", "хотят": "хочет", "живут": "живёт"}
_VERB_SUFFIX = [("ются", "ется"), ("ятся", "ится"), ("атся", "ится"), ("лись", "лось"), ("ают", "ает"),
                ("яют", "яет"), ("уют", "ует"), ("еют", "еет"), ("ят", "ит"), ("ат", "ит"), ("ут", "ет"),
                ("ют", "ет"), ("ли", "ло")]


def _agree_verb(w: str) -> str:
    low = w.lower()
    if low in _VERB_SPECIAL:
        return _keep_case(w, _VERB_SPECIAL[low])
    if len(low) < 4:
        return w
    for a, b in _VERB_SUFFIX:
        if low.endswith(a):
            return _keep_case(w, low[: -len(a)] + b) if w[:1].isupper() or w.islower() else w
    return w


def _money_nominative(m) -> str:
    before, sp1, sp2, neg, after = m.group(1), m.group(2), m.group(3), m.group(4), m.group(5)
    core = re.search(r"деньги", m.group(0), flags=re.I).group(0)
    out = ""
    if before:
        low = before.lower()
        if low in _PRON:
            before = _keep_case(before, _PRON[low])
        elif low in _PAST_BEFORE:
            before = _keep_case(before, low[:-4] + "лось" if low.endswith("лись") else low[:-2] + "ло")
        elif low.endswith("ые") and len(low) > 4:
            before = _keep_case(before, low[:-2] + "ое")
        out += before + sp1
    out += _keep_case(core, "благополучие")
    if after:
        out += sp2 + (neg or "") + _agree_verb(after)
    return out


# имя автора: «Светлана Шарнова» во всех падежах → «мастер-практик» в том же падеже
_MASTER = {"а": "мастер-практик", "ы": "мастера-практика", "е": "мастеру-практику", "у": "мастера-практика",
           "ой": "мастером-практиком", "ою": "мастером-практиком"}
_PRACT = r"мастер\w*[-\s]практик\w*"
_FULL_NAME = re.compile(r"(?P<pre>\b" + _PRACT + r"[\s,]*)?\b(?:Светлан(?P<end>ой|ою|а|ы|е|у)(?:\s+Александровн\w*)?"
                        r"(?:\s+Шарнов\w*)?|Шарнов\w*)\b(?P<post>\s*,?\s*" + _PRACT + r")?", re.I)


def replace_gender(text: str) -> str:
    """Автор — женщина: «я думал» → «я думала», «я пришёл» → «я пришла»."""
    if not text:
        return text

    def sub(m):
        verb = m.group(3)
        if verb.lower() in _NOT_VERBS:
            return m.group(0)
        fem = verb[:-2] + "ла" if verb.lower().endswith("ёл") else verb + "а"
        return m.group(1) + m.group(2) + " " + _keep_case(verb, fem.lower()) if verb[:1].isupper() else m.group(1) + m.group(2) + " " + fem

    return _MASC_RX.sub(sub, text)


def replace_brand(text: str) -> str:
    """Решение Светланы 21.12: SHARNOVA и #SHARNOVA в публичных текстах не пишем."""
    if not text:
        return text
    text = re.sub(r"(?<![\w@])#sharnova\w*", "", text, flags=re.I)
    text = re.sub(r"\bпод\s+sharnova(\s+ai)?\b", "под блог @sekret_bazi", text, flags=re.I)
    text = re.sub(r"\b(бренд\w*\s+)?(?<![@\w.])sharnova(\s+ai)?\b(?!\.\w)", "@sekret_bazi", text, flags=re.I)
    text = re.sub(r"(@sekret_bazi)(\W+@sekret_bazi)+", r"\1", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return re.sub(r"[ \t]+\n", "\n", text).strip(" \t") if text.strip() else text


def replace_name(text: str) -> str:
    """Правило Светланы: имя и фамилию в публичных текстах не пишем."""
    if not text:
        return text

    def sub(m):
        at_start = not text[:m.start()].strip() or bool(re.search(r"[.!?\n]\s*$", text[:m.start()]))
        pre, post = m.group("pre"), m.group("post")
        if pre:
            return pre.rstrip(" ,") + ("" if not post else "")
        if post:
            word = post.strip(" ,")
        else:
            end = (m.group("end") or "").lower()
            if not end:
                return ""
            word = _MASTER.get(end, "мастер-практик")
        return word[:1].upper() + word[1:] if at_start else word[:1].lower() + word[1:]

    text = _FULL_NAME.sub(sub, text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\s+([,.!?:;])", r"\1", text)
    text = re.sub(r"\(\s*\)", "", text)
    return text


def replace_money(text: str) -> str:
    """Бренд-правило: «деньги» → «благополучие», «денежный» → «финансовый» (с сохранением регистра)."""
    if not text:
        return text
    for rx, fn in _MONEY_SPECIAL:
        text = re.sub(rx, lambda m, f=fn: _keep_case(m.group(0), f(m).lower()), text, flags=re.I)
    text = re.sub(r"(?:\b(\w+)(\s+))?\bденьги\b(?:(\s+)(не\s+)?([а-яё]+))?", _money_nominative, text, flags=re.I)
    text = re.sub(r"\b(деньги|денег|деньгами|деньгам|деньгах|деньгу)\b",
                  lambda m: _keep_case(m.group(0), _MONEY_FORMS[m.group(0).lower()]), text, flags=re.I)
    text = re.sub(r"\bденежн(\w*)", lambda m: _keep_case(m.group(0), "финансов" + m.group(1).lower()), text, flags=re.I)
    return text


_EXP_WORDS = r"(практику(?:ю|ет)|работаю|занимаюсь|консультирую|мастер\w*-практик\w*|мастер\w*|практик\w*)"


def replace_experience(text: str) -> str:
    """Решение Светланы 21.12: стаж в текстах не упоминаем — убираем саму фразу о годах, остальное оставляем."""
    if not text:
        return text
    text = re.sub(r"(?i)\b" + _EXP_WORDS + r"([^.!?\n|]{0,40}?)\s*,?\s*с\s+(?:19|20)\d\d\s*(?:года|г\.)",
                  lambda m: m.group(1) + m.group(2), text)
    text = re.sub(r"(?i)\s*,?\s*с\s+многолетн\w*\s+(?:опыт|практик)\w*", "", text)
    def mid(repl):
        # в начале предложения фраза о стаже — подлежащее: такое предложение уберёт общий фильтр
        def f(m):
            before = text_ref[0][:m.start()]
            if not before.strip() or re.search(r"[.!?\n|]\s*$", before):
                return m.group(0)
            return repl(m) if callable(repl) else repl
        return f

    text_ref = [text]
    text = re.sub(r"(?i)\bмноголетн\w*\s+(опыт|практик)(\w*)", mid(lambda m: m.group(1) + m.group(2)), text)
    text_ref[0] = text
    text = re.sub(r"(?i)\s*,?\s*(?:более|свыше|уже\s+более|уже\s+свыше)?\s*\b\d+\s*\+?\s*(?:лет|года|год)\s+(?:практик|опыт|работ|стаж)\w*", mid(""), text)
    text_ref[0] = text
    text = re.sub(r"(?i)\s*,?\s*\b\d+[-‑]?\s*летн\w*\s+(?:опыт|практик|стаж)\w*", mid(""), text)
    # «Практикую.» без продолжения ничего не говорит — такое предложение уберёт общий фильтр ниже
    return re.sub(r"[ \t]{2,}", " ", text)


_BARE_EXP = re.compile(r"(?i)(?:^|(?<=[.!?|]\s)|(?<=\|))\s*(?:практику(?:ю|ет)|я\s+практикую)\s*[.!?]?\s*(?=$|\|)", re.M)


def drop_violations(text: str) -> str:
    """Последний рубеж: убирает предложения с нарушениями, сохраняя строки и таблицы."""
    text = _BARE_EXP.sub("", replace_experience(text))
    out_lines = []
    for line in text.split("\n"):
        if not _sentence_bad(line):
            out_lines.append(line)
            continue
        if line.strip().startswith("|"):
            cells = line.split("|")
            cells = [" ".join(s for s in re.split(r"(?<=[.!?])\s+", c) if not _sentence_bad(s)) if _sentence_bad(c) else c
                     for c in cells]
            out_lines.append("|".join(cells))
            continue
        parts = re.split(r"(?<=[.!?])\s+", line)
        kept = [p for p in parts if not _sentence_bad(p)]
        if kept:
            out_lines.append(" ".join(kept))
    result = replace_gender(replace_brand(replace_name(replace_money("\n".join(out_lines)))))
    return re.sub(r"\n{3,}", "\n\n", result).strip()


def clean_text(text: str) -> str:
    """Чистка короткого текста (хук, подпись, тема) без обращения к Gemini."""
    return drop_violations(text or "")


REWRITE_PROMPT = """Перепиши текст ниже, сохранив смысл, структуру, разметку и длину, но убрав нарушения правил.
{rules}
Найденные нарушения:
{violations}

Верни только исправленный текст, без пояснений.

Текст:
{text}"""


def rewrite_prompt(text: str, violations: list[str]) -> str:
    return REWRITE_PROMPT.format(rules=GUARD_RULES, violations="\n".join(f"- {v}" for v in violations), text=text)
