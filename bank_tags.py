"""Russian and English search terms for the legacy Tu-154M sound banks."""

import re
from pathlib import PurePosixPath


_WIND = ("Ветер", "ветер ветра обдув воздушный поток аэродинамический шум wind airflow airspeed")
_ROLL = ("Шасси", "шасси качение пробег руление ground roll rolling tires wheels taxi")
_FLAPS = ("Механизация", "механизация закрылки закрылков flaps high lift")
_APU = ("ВСУ", "всу apu вспомогательная силовая установка auxiliary power unit")
_ENGINE = ("Двигатели", "двигатель двигатели д-30ку d-30ku d30ku engine turbofan")
_GEAR = ("Шасси", "механизация шасси опоры landing gear")
_TOUCHDOWN = ("Шасси", "касание посадка шасси landing touchdown")
_DOOR = ("Двери", "дверь двери выход door exit")
_PANEL = ("Панель", "панель кабина управление щелчок cockpit panel click switch")
_WARNING = ("Сигналы", "сигнал сигнализация предупреждение warning alarm annunciation")
_EXACT = {
    "154wind_2": _WIND,
    "154_rolling": _ROLL,
    "flaps154": _FLAPS,
    "flaps154m": _FLAPS,
    "154_geardown_l": (_GEAR[0], _GEAR[1] + " выпуск extend down"),
    "154_gearup_l": (_GEAR[0], _GEAR[1] + " уборка retract up"),
    "nos_154": (_TOUCHDOWN[0], _TOUCHDOWN[1] + " передняя опора nose gear"),
    "osn_154": (_TOUCHDOWN[0], _TOUCHDOWN[1] + " основные опоры main gear"),
    "door_large_open": (_DOOR[0], _DOOR[1] + " открытие open"),
    "door_large_close": (_DOOR[0], _DOOR[1] + " закрытие close"),
    "hol_vsu": _APU,
    "vsu_strt": (_APU[0], _APU[1] + " запуск пуск start startup"),
    "vsu_act": (_APU[0], _APU[1] + " работа цикл run running loop"),
    "vsu_shut": (_APU[0], _APU[1] + " останов выключение stop shutdown"),
    "scv": ("Системы", "системы скв кондиционирование вентиляция воздух air conditioning ventilation hvac"),
    "electric1": ("Системы", "системы электрика гироскоп electric electrical gyro"),
    "mute": ("Тишина", "тишина заглушка без звука mute silent silence placeholder"),
    "tumb_fix": (_PANEL[0], _PANEL[1] + " тумблер тумблеры фиксация toggle latching"),
    "tumb_no_fix": (_PANEL[0], _PANEL[1] + " тумблер тумблеры без фиксации toggle momentary"),
    "galetn": (_PANEL[0], _PANEL[1] + " галетник поворотный переключатель переключатели rotary selector"),
    "small_switch": (_PANEL[0], _PANEL[1] + " малый переключатель переключатели small switch"),
    "kolp": (_PANEL[0], _PANEL[1] + " колпачок колпачки крышка guard cover"),
    "sirena": (_WARNING[0], _WARNING[1] + " сирена siren"),
    "sirena_pr": (_WARNING[0], _WARNING[1] + " сирена siren"),
    "dinamik": ("Сигналы", "динамик loudspeaker speaker"),
    "dinamik_pr": ("Сигналы", "динамик loudspeaker speaker"),
    "telefony": ("Системы", "телефоны гарнитура headset headphones"),
}
_ENGINE_NAME = re.compile(r"x?b[abc]n[12](?:[0-9]|strt|shut|tm?)")
_SECTION_RULES = (
    (r"apu(?:[._].*)?", _APU),
    (r"(?:starter|combstart)[abc](?:\..*)?", (_ENGINE[0], _ENGINE[1] + " запуск пуск start startup")),
    (r"shutdown[abc](?:\..*)?", (_ENGINE[0], _ENGINE[1] + " останов выключение stop shutdown")),
    (r"jet_whine(?:\..*)?", (_ENGINE[0], _ENGINE[1] + " свист турбина jet whine")),
    (r"combustion(?:\..*)?", (_ENGINE[0], _ENGINE[1] + " реактивная тяга combustion thrust")),
    (r"wind_sound(?:\..*)?", _WIND),
    (r"(?:center|left|right)_touchdown(?:\..*)?", _TOUCHDOWN),
    (r"ground_roll\d*(?:\..*)?", _ROLL),
    (r"gear_(?:up|down)(?:\..*)?", _GEAR),
    (r"flaps(?:\..*)?", _FLAPS),
    (r"exit_(?:open|close)(?:\..*)?", _DOOR),
    (r".*warning.*|ap_disengage_sound", _WARNING),
    (r"gyro_sound", ("Системы", "системы гироскоп gyro")),
)


def classify(path: str, sections: list[str]) -> tuple[str, str]:
    """Return a short Russian category and deduplicated bilingual search terms."""
    member = PurePosixPath(path.replace("\\", "/"))
    stem = member.stem.casefold()
    normalized_sections = [section.strip().casefold() for section in sections if section.strip()]
    section_matches = [
        result
        for pattern, result in _SECTION_RULES
        if any(re.fullmatch(pattern, section) for section in normalized_sections)
    ]

    if member.suffix.casefold() == ".cfg":
        return "Конфигурация", f"конфигурация настройки config cfg {stem}"
    if member.suffix.casefold() in {".rtf", ".diz", ".txt"}:
        return "Документация", f"документация описание авторы credits readme {stem}"
    if any(re.fullmatch(r"crew_\w+", part.casefold()) for part in member.parts[:-1]):
        category, tags = "Голоса экипажа", "голос речь экипаж переговоры реплики crew voice speech callouts"
        return category, f"{tags} {member.parent.name.casefold()} {stem}"

    category, tags = _EXACT.get(stem, ("Не определено", ""))
    if _ENGINE_NAME.fullmatch(stem):
        category, tags = _ENGINE
        tags += " снаружи внешний exterior external outside" if stem.startswith("x") else " внутри кабина interior internal cockpit"
        if stem.endswith("strt"):
            tags += " запуск пуск start startup"
        elif stem.endswith("shut"):
            tags += " останов выключение stop shutdown"

    if section_matches and category == "Не определено":
        category, tags = section_matches[0]
    if stem != "mute":
        tags += " " + " ".join(section_tags for _, section_tags in section_matches)
    terms = [*tags.split(), stem, *normalized_sections]
    return category, " ".join(dict.fromkeys(terms))
