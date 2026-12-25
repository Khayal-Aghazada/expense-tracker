import re
from pathlib import Path

from app.core.errors import ERROR_CODES, FALLBACK_CODE, INTERNAL_ERROR_CODE

FRONTEND_JS = Path(__file__).resolve().parents[2] / "frontend" / "js"
LOCALES_DIR = FRONTEND_JS / "locales"
LANGUAGES = ("en", "ru")
ENTRY = re.compile(r'^\s*"([^"]+)":\s*"((?:[^"\\]|\\.)*)",\s*$')
PLURAL_SUFFIX = re.compile(r"\.(zero|one|two|few|many|other)$")
PLACEHOLDER = re.compile(r"\{(\w+)\}")
STATIC_KEY_USE = re.compile(r'\bt[n]?\(\s*"([\w.]+)"')


def read_lines(language):
    return (LOCALES_DIR / f"{language}.js").read_text(encoding="utf-8").splitlines()


def read_entries(language):
    return [match.groups() for match in map(ENTRY.match, read_lines(language)) if match]


def keys_of(language):
    return [key for key, _ in read_entries(language)]


def base_keys(language):
    return {PLURAL_SUFFIX.sub("", key) for key in keys_of(language)}


def test_every_locale_line_is_a_flat_entry():
    for language in LANGUAGES:
        body = [line for line in read_lines(language) if line.strip() and line not in ("export default {", "};")]
        assert all(ENTRY.match(line) for line in body)


def test_locales_have_no_duplicate_keys():
    for language in LANGUAGES:
        keys = keys_of(language)
        assert len(keys) == len(set(keys))


def test_en_and_ru_have_same_keys():
    assert base_keys("en") == base_keys("ru")


def test_plural_groups_define_other_form():
    for language in LANGUAGES:
        keys = set(keys_of(language))
        groups = {PLURAL_SUFFIX.sub("", key) for key in keys if PLURAL_SUFFIX.search(key)}
        assert all(f"{group}.other" in keys for group in groups)


def test_russian_plural_groups_define_all_forms():
    keys = set(keys_of("ru"))
    groups = {PLURAL_SUFFIX.sub("", key) for key in keys if PLURAL_SUFFIX.search(key)}
    assert all({f"{group}.{form}" for form in ("one", "few", "many", "other")} <= keys for group in groups)


def test_placeholders_match_between_locales():
    def placeholders(language):
        found = {}
        for key, value in read_entries(language):
            found.setdefault(PLURAL_SUFFIX.sub("", key), set()).update(PLACEHOLDER.findall(value))
        return found

    assert placeholders("en") == placeholders("ru")


def test_every_backend_error_code_has_a_message():
    codes = {*ERROR_CODES.values(), FALLBACK_CODE, INTERNAL_ERROR_CODE, "network", "wrong_password"}
    assert {f"error.{code}" for code in codes} <= set(keys_of("en"))


def test_statically_used_keys_exist():
    used = {key for path in FRONTEND_JS.rglob("*.js") if path.parent != LOCALES_DIR for key in STATIC_KEY_USE.findall(path.read_text(encoding="utf-8"))}
    assert used
    assert {key for key in used if not {key, f"{key}.other"} & set(keys_of("en"))} == set()
