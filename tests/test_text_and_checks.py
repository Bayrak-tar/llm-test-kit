import pytest

from llm_test_kit.checks import CheckContext, evaluate, parse_expected
from llm_test_kit.text import contains, find_numbers


def passes(name, value, answer, context="", question="", judge=None):
    expected = parse_expected(name, value, bool(context))
    return evaluate({name: expected}, answer, CheckContext(question, context, judge))[0]["passed"]


@pytest.mark.parametrize(
    ("text", "phrase", "expected"),
    [
        ("ISPARTA'da", "ısparta", True),
        ("İSTANBUL", "istanbul", True),
        ("Başkent Ankara’dır.", "Ankara'dır", True),
        ("Ankara", "kara", False),
        ("150 gün", "15", False),
        ("15 gün", "15", True),
        ("iki\n  satır", "iki satır", True),
    ],
)
def test_contains_is_turkish_aware(text, phrase, expected):
    assert contains(text, phrase) is expected


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("1.250 TL", 1250),
        ("1.250,50 TL", 1250.5),
        ("3,5", 3.5),
        ("3.5", 3.5),
        ("%20", 20),
        ("0.125", 0.125),
        ("1.000.000", 1_000_000),
        ("12.05.2026", 2026),
        ("Bitiş 2024.", 2024),
    ],
)
def test_number_formats(text, value):
    assert passes("number", value, text)


def test_list_markers_are_not_numbers():
    assert find_numbers("1. elma\n2) armut") == []


@pytest.mark.parametrize(
    ("name", "value", "good", "bad"),
    [
        ("contains", ["a", "b"], "a b", "a"),
        ("contains_any", ["a", "b"], "b", "c"),
        ("not_contains", "a", "b", "a"),
        ("equals", "Evet", "evet.", "evet, doğru"),
        ("regex", r"\d{2}", "12", "1"),
        ("number", 15, "15 gün", "150 gün"),
        ("max_words", 2, "bir iki", "bir iki üç"),
        ("json_keys", "ad", '```json\n{"ad": 1}\n```', '{"soyad": 1}'),
    ],
)
def test_checks_accept_and_reject(name, value, good, bad):
    assert passes(name, value, good)
    assert not passes(name, value, bad)


def test_grounded_numbers_catches_invented_number():
    context = "Ücret 1.250 TL."
    assert passes("grounded_numbers", True, "1250 TL, 2 taksit", context, "2 taksit ne kadar?")
    assert not passes("grounded_numbers", True, "1.300 TL", context)


def test_empty_answer_never_passes():
    assert not passes("not_contains", "a", "  ")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("contians", "a"),
        ("contains", []),
        ("contains", ""),
        ("contains", True),
        ("number", "5"),
        ("number", -1),
        ("max_words", 0),
        ("regex", "("),
        ("grounded_numbers", True),
        ("judge", ""),
    ],
)
def test_invalid_expectations_are_rejected(name, value):
    with pytest.raises(ValueError):
        parse_expected(name, value, has_context=False)


@pytest.mark.parametrize(
    ("expected", "answer", "ok"),
    [
        ("Kordon'da", "Kordon", True),
        ("30 günde", "30 gün", True),
        ("30 günde", "30", True),
        ("30 günde", "30 ay", False),
        ("30 günde", "31 gün", False),
        ("2016 yılında", "2016'da kuruldu", True),
        ("2016 yılında", "Şirket 2016 Mart ayında kuruldu", True),
        ("16 yaşında", "En az 16", True),
        ("350 TL", "350 liradır", True),
        ("1.250 TL", "1250 TL", True),
        ("350 TL", "350 dolar", False),
        ("yüzde 20", "%20", True),
        ("3 iş günü", "3 gün", True),
        ("08.00 ile 22.00", "08.00-22.00", True),
        ("08.00 ile 22.00", "08.00", False),
        ("17 Nisan", "17 Mayıs", False),
        ("Metinde yok", "Çanakkale", False),
        ("Burak Tunalı", "Nazlı Erdem", False),
    ],
)
def test_answer_ignores_suffixes_but_not_meaning(expected, answer, ok):
    assert passes("answer", expected, answer) is ok


def test_foreign_letters_are_caught():
    assert not passes("no_foreign_letters", True, "16 yaş以上")
    assert not passes("no_foreign_letters", True, "Привет")
    assert passes("no_foreign_letters", True, "Âlim, naïve, π ve µ: 5 ₺ 🙂")
    assert passes("no_foreign_letters", True, "Tabelada 東京 yazıyor", "Tabela: 東京")
