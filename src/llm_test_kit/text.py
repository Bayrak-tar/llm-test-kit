"""Türkçe metin ve sayı karşılaştırması için yardımcılar."""

import re
import unicodedata

_FOLD = str.maketrans({"İ": "i", "I": "i", "ı": "i", "’": "'", "‘": "'", "“": '"', "”": '"'})
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_UNITS = (
    ("gun",),
    ("hafta",),
    ("ay",),
    ("yil", "sene"),
    ("saat",),
    ("dakika", "dk"),
    ("saniye", "sn"),
    ("yas",),
    ("tl", "lira", "₺"),
    ("dolar", "$"),
    ("euro", "avro", "€"),
    ("kisi",),
    ("yuzde", "%"),
)
# Birimin alabileceği ekler: günde, günü, günlük, yılında, saatte. "ayrıca" ay sayılmaz.
_UNIT_SUFFIX = r"(?:[dt][aei]\w*|l[iu]k\w*|[iuea]\w{0,4})?"
_FILLERS = set("her en az fazla toplam icinde icin ile ve arasi arasinda bir is".split())
_LIST_MARKER = re.compile(r"^\s*\d+[.)]\s+", re.MULTILINE)


def normalize(text: str) -> str:
    """Büyük/küçük harf ve boşluk farklarını giderir.

    Python'da "İ".lower() iki karakter üretir, "I".lower() ise "ı" değil "i" verir. Bu yüzden
    İ, I, i ve ı aynı harfe indirgenir; "ISPARTA", "Isparta" ve "ısparta" eşleşir.
    """
    folded = unicodedata.normalize("NFC", text).translate(_FOLD).lower()
    return " ".join(folded.split())


def contains(text: str, phrase: str) -> bool:
    """İfadeyi kelime başından arar.

    Türkçe ekler sona geldiği için "Ankara", "Ankara'dadır" içinde bulunur; ama "kara" bulunmaz.
    Rakamla biten ifadeden sonra rakam gelemez: "15", "150" ile eşleşmez.
    """
    needle = normalize(phrase)
    before = r"(?<!\w)" if needle[0].isalnum() else ""
    after = r"(?!\d)" if needle[-1].isdigit() else ""
    return re.search(before + re.escape(needle) + after, normalize(text)) is not None


def _readings(token: str) -> set[float]:
    """Bir sayı yazımının olası değerleri. "1.250" hem 1250 hem 1,25 olabilir."""
    values = set()
    for thousands, decimal in ((".", ","), (",", ".")):
        t, d = re.escape(thousands), re.escape(decimal)
        if re.fullmatch(rf"(?:\d+|[1-9]\d{{0,2}}(?:{t}\d{{3}})+)(?:{d}\d+)?", token):
            values.add(float(token.replace(thousands, "").replace(decimal, ".")))
    return values


def find_numbers(text: str) -> list[tuple[str, set[float]]]:
    """Metindeki sayıları (yazım, olası değerler) olarak döndürür. Liste numaraları sayılmaz."""
    found = []
    text = _LIST_MARKER.sub("", text)
    for match in _NUMBER.finditer(text):
        token = match.group()
        values = _readings(token)
        if values:
            found.append((token, values))
        else:  # 12.05.2026 gibi tarih ve sürüm yazımları
            found.extend((part, {float(part)}) for part in re.split(r"[.,]", token))
    return found


def _unit_of(word: str) -> int | None:
    plain = normalize(word).translate(str.maketrans("üöşğç", "uosgc"))
    for index, stems in enumerate(_UNITS):
        if any(re.fullmatch(re.escape(stem) + _UNIT_SUFFIX, plain) for stem in stems):
            return index
    return None


def _is_filler(word: str) -> bool:
    return normalize(word).translate(str.maketrans("üöşğç", "uosgc")) in _FILLERS


def _numbers_with_units(text: str) -> list[tuple[set[float], int | None]]:
    """Her sayıyı, varsa hemen sonrasındaki (veya önündeki "yüzde" gibi) birimiyle döndürür."""
    text = _LIST_MARKER.sub("", text)
    found = []
    for match in _NUMBER.finditer(text):
        after = re.findall(r"[^\W\d]+|[₺$€%]", re.split(r"[.,;:!?\n]", text[match.end() :])[0])[:2]
        before = re.findall(r"[^\W\d]+|[₺$€%]", text[: match.start()])[-1:]
        # "3 iş günü" için ikinci kelimeye bakılır; "2016 Mart ayı" için bakılmaz.
        after = after if after and _is_filler(after[0]) else after[:1]
        if text[match.end() : match.end() + 1] in {"'", "’"}:
            after = []  # 2016'da: kesme işaretinden sonra birim değil ek gelir.
        sign = [
            w
            for w in before
            if _unit_of(w) is not None and w.lower() in {"%", "yüzde", "₺", "$", "€"}
        ]
        units = [unit for unit in map(_unit_of, sign + after) if unit is not None]
        found.extend(
            (values, units[0] if units else None) for _, values in find_numbers(match.group())
        )
    return found


def matches_answer(text: str, expected: str) -> bool:
    """Beklenen cevabı, Türkçe ek farklarına takılmadan arar.

    "30 günde" beklenirken "30 gün" veya "30", "Kordon'da" beklenirken "Kordon" kabul edilir.
    Birim açıkça farklıysa ("30 ay") sayı aynı olsa da kabul edilmez.
    """
    if contains(text, expected):
        return True
    wanted = _numbers_with_units(expected)
    words = re.findall(r"[^\W\d]+", re.sub(r"(?<=\d)['’]\w+", "", expected))
    if wanted and all(_unit_of(word) is not None or _is_filler(word) for word in words):
        given = _numbers_with_units(text)
        return all(
            any(v & values and (unit is None or u is None or u == unit) for v, u in given)
            for values, unit in wanted
        )
    # Özel adlarda ek kesme işaretiyle ayrılır; işaretten sonrası anlamı değiştirmeden atılabilir.
    bare = re.sub(r"['’]\w+$", "", expected.strip())
    return bool(bare) and bare != expected.strip() and contains(text, bare)


_FOREIGN_SCRIPTS = (
    "CJK",
    "HIRAGANA",
    "KATAKANA",
    "HANGUL",
    "BOPOMOFO",
    "CYRILLIC",
    "ARABIC",
    "HEBREW",
    "THAI",
    "DEVANAGARI",
    "BENGALI",
    "TAMIL",
    "ARMENIAN",
    "GEORGIAN",
)


def foreign_letters(text: str, source: str = "") -> str:
    """Türkçe cevaba karışan, kaynakta da geçmeyen yabancı yazı karakterlerini döndürür.

    Yunan harfleri formüllerde kullanıldığı için sayılmaz.
    """
    return "".join(
        char
        for char in dict.fromkeys(text)
        if char not in source and unicodedata.name(char, "").startswith(_FOREIGN_SCRIPTS)
    )
