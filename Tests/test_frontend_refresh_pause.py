"""Tests statiques du bouton de pause/reprise de l'actualisation automatique.

Analyse uniquement le texte de ``index.html``, ``js/app.js`` et ``css/style.css``
(lecture seule, aucun réseau, aucun navigateur, aucune exécution JS).
Les commentaires JS et CSS sont retirés avant analyse ; les chaînes, gabarits
et littéraux regex JS sont reconnus pour ne pas fausser l'appariement des
accolades. Aucune assertion ne dépend d'un numéro de ligne.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

REFRESH_KEYS = ("refresh.pause", "refresh.resume", "freshness.paused")
STORAGE_LITERAL = "pitchside:refreshPaused"

_REGEX_PREFIX_CHARS = set("([{,;:=!?&|+-*%^~<>")
_REGEX_PREFIX_WORDS = {
    "return",
    "typeof",
    "case",
    "throw",
    "else",
    "in",
    "of",
    "new",
    "delete",
    "void",
    "yield",
    "await",
    "do",
    "instanceof",
}


def _read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Outils d'analyse JS (commentaires, chaînes, regex, accolades)
# ---------------------------------------------------------------------------


def _is_regex_start(chars, pos: int) -> bool:
    """Heuristique : le '/' en position ``pos`` ouvre-t-il un littéral regex ?"""
    j = pos - 1
    while j >= 0 and chars[j].isspace():
        j -= 1
    if j < 0:
        return True
    ch = chars[j]
    if ch in _REGEX_PREFIX_CHARS:
        return True
    if ch.isalnum() or ch in "_$":
        end = j + 1
        while j >= 0 and (chars[j].isalnum() or chars[j] in "_$"):
            j -= 1
        word = "".join(chars[j + 1 : end])
        return word in _REGEX_PREFIX_WORDS
    return False


def _skip_string(source: str, start: int) -> int:
    quote = source[start]
    i = start + 1
    n = len(source)
    while i < n:
        ch = source[i]
        if ch == "\\":
            i += 2
            continue
        if ch == quote:
            return i + 1
        if ch == "\n" and quote != "`":
            return i
        i += 1
    return n


def _skip_regex(source: str, start: int) -> int:
    i = start + 1
    n = len(source)
    in_class = False
    while i < n:
        ch = source[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "[" and not in_class:
            in_class = True
        elif ch == "]" and in_class:
            in_class = False
        elif ch == "/" and not in_class:
            i += 1
            while i < n and source[i].isalpha():
                i += 1
            return i
        elif ch == "\n":
            return i
        i += 1
    return n


def _literal_end(source: str, index: int) -> int | None:
    """Fin du littéral (chaîne, gabarit, regex) commençant à ``index``."""
    ch = source[index]
    if ch in "'\"`":
        return _skip_string(source, index)
    if ch == "/":
        if index + 1 < len(source) and source[index + 1] in "/*":
            return None  # commentaire non retiré : laissé au traitement appelant
        if _is_regex_start(source, index):
            return _skip_regex(source, index)
    return None


def _strip_js_comments(source: str) -> str:
    """Retire // et /* */ en préservant exactement la longueur et les sauts de ligne."""
    out: list[str] = []
    i = 0
    n = len(source)
    while i < n:
        ch = source[i]
        if ch in "'\"`":
            end = _skip_string(source, i)
            out.extend(source[i:end])
            i = end
            continue
        if ch == "/" and i + 1 < n:
            nxt = source[i + 1]
            if nxt == "/":
                end = i + 2
                while end < n and source[end] != "\n":
                    end += 1
                out.extend("\n" if c == "\n" else " " for c in source[i:end])
                i = end
                continue
            if nxt == "*":
                found = source.find("*/", i + 2)
                end = n if found == -1 else found + 2
                out.extend("\n" if c == "\n" else " " for c in source[i:end])
                i = end
                continue
            if _is_regex_start(out, i):
                end = _skip_regex(source, i)
                out.extend(source[i:end])
                i = end
                continue
        out.append(ch)
        i += 1
    result = "".join(out)
    assert len(result) == len(source), "retrait des commentaires JS : longueur modifiée"
    return result


def _find_matching(source: str, open_index: int, opener: str = "{", closer: str = "}") -> int:
    """Index du délimiteur fermant correspondant, en ignorant chaînes et regex."""
    depth = 0
    i = open_index
    n = len(source)
    while i < n:
        end = _literal_end(source, i)
        if end is not None and end > i:
            i = end
            continue
        ch = source[i]
        if ch == opener:
            depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _extract_js_function(code: str, name: str) -> tuple[str | None, int]:
    match = re.search(rf"\bfunction\s+{re.escape(name)}\s*\([^)]*\)\s*\{{", code)
    if not match:
        return None, -1
    open_brace = match.end() - 1
    close_brace = _find_matching(code, open_brace)
    if close_brace == -1:
        return None, -1
    return code[open_brace + 1 : close_brace], match.start()


def _js_brace_pairs(source: str) -> list[tuple[int, int]]:
    """Paires (ouvrante, fermante) des blocs { ... } hors chaînes/regex."""
    pairs: list[tuple[int, int]] = []
    stack: list[int] = []
    i = 0
    n = len(source)
    while i < n:
        end = _literal_end(source, i)
        if end is not None and end > i:
            i = end
            continue
        ch = source[i]
        if ch == "{":
            stack.append(i)
        elif ch == "}" and stack:
            pairs.append((stack.pop(), i))
        i += 1
    return pairs


def _find_functions_by_body(code: str, body_pattern: str) -> list[tuple[str, str]]:
    """Fonctions ``function nom(...) { ... }`` dont le corps correspond au motif."""
    results: list[tuple[str, str]] = []
    for match in re.finditer(
        r"\bfunction\s+([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*\{", code
    ):
        open_brace = match.end() - 1
        close_brace = _find_matching(code, open_brace)
        if close_brace == -1:
            continue
        body = code[open_brace + 1 : close_brace]
        if re.search(body_pattern, body):
            results.append((match.group(1), body))
    return results


def _assert_analysis_helpers_self_check() -> None:
    """Auto-validation rapide des aides d'analyse statique (chaînes, commentaires, regex)."""
    sample = (
        'const s = "}"; // commentaire } outline: 0\n'
        "const re = /[&<>\"']/g;\n"
        'function f() { /* } outline: 0 */ return { a: "{" }; }\n'
    )
    stripped = _strip_js_comments(sample)
    assert len(stripped) == len(sample), (
        "aide JS : le retrait des commentaires doit préserver la longueur"
    )
    assert stripped.count("\n") == sample.count("\n"), (
        "aide JS : le retrait des commentaires doit préserver les sauts de ligne"
    )
    assert '"}"' in stripped and "/[&<>\"']/g" in stripped, (
        "aide JS : les chaînes et littéraux regex doivent être préservés"
    )
    assert "commentaire" not in stripped and "outline" not in stripped, (
        "aide JS : le contenu des commentaires // et /* */ doit être retiré"
    )
    fn_match = re.search(r"\bfunction\s+f\s*\(\s*\)\s*\{", stripped)
    assert fn_match, "aide JS : auto-test, fonction f() introuvable après retrait"
    fn_open = fn_match.end() - 1
    fn_close = _find_matching(stripped, fn_open)
    assert fn_close == stripped.rfind("}"), (
        "aide JS : l'appariement d'accolades doit ignorer les accolades des "
        "chaînes, commentaires et regex (auto-test)"
    )
    paren_sample = 'call(")") // )\n'
    stripped_paren = _strip_js_comments(paren_sample)
    paren_open = stripped_paren.index("(")
    assert _find_matching(stripped_paren, paren_open, "(", ")") == stripped_paren.rfind(")"), (
        "aide JS : l'appariement de parenthèses doit ignorer les parenthèses "
        "dans les chaînes et commentaires (auto-test)"
    )
    css_sample = "/* outline: 0 } */\n.a { color: red; }\n"
    stripped_css = _strip_css_comments(css_sample)
    assert len(stripped_css) == len(css_sample), (
        "aide CSS : le retrait des commentaires doit préserver la longueur"
    )
    assert "outline" not in stripped_css and stripped_css.count("\n") == css_sample.count("\n"), (
        "aide CSS : le contenu des commentaires /* */ doit être retiré sans "
        "perdre les sauts de ligne (auto-test)"
    )
    assert _css_brace_pairs(stripped_css) == [(stripped_css.index("{"), stripped_css.rfind("}"))], (
        "aide CSS : les accolades hors commentaires doivent être correctement appariées (auto-test)"
    )



def _html_attr(tag: str, name: str) -> str | None:
    pattern = re.compile(
        rf"""(?<![\w-]){re.escape(name)}\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))""",
        re.IGNORECASE | re.DOTALL,
    )
    match = pattern.search(tag)
    if not match:
        return None
    for group in match.groups():
        if group is not None:
            return group
    return None


# ---------------------------------------------------------------------------
# 1. Markup du bouton #refresh-toggle dans index.html
# ---------------------------------------------------------------------------


def test_index_refresh_toggle_button_markup():
    html = _read("index.html")

    section_match = re.search(
        r"""<section\b[^>]*(?<![\w-])id\s*=\s*["']scores["'][^>]*>""",
        html,
        re.IGNORECASE | re.DOTALL,
    )
    assert section_match, "index.html : <section id=\"scores\"> introuvable"
    section_end = html.find("</section>", section_match.end())
    assert section_end != -1, "index.html : balise </section> de #scores introuvable"
    section = html[section_match.start() : section_end]

    button_match = re.search(
        r"""<button\b[^>]*(?<![\w-])id\s*=\s*["']refresh-toggle["'][^>]*>""",
        section,
        re.IGNORECASE | re.DOTALL,
    )
    assert button_match, (
        "index.html : bouton id=\"refresh-toggle\" introuvable dans <section id=\"scores\">"
    )
    close_button = section.find("</button>", button_match.end())
    assert close_button != -1, "index.html : </button> du bouton #refresh-toggle introuvable"
    button_tag = button_match.group(0)
    element = section[button_match.start() : close_button + len("</button>")]

    assert (_html_attr(button_tag, "type") or "").strip().lower() == "button", (
        "index.html : #refresh-toggle doit être un <button type=\"button\"> "
        f"(balise ouvrante : {button_tag!r})"
    )
    assert _html_attr(button_tag, "data-i18n") == "refresh.pause", (
        "index.html : #refresh-toggle doit porter data-i18n=\"refresh.pause\" "
        f"(balise ouvrante : {button_tag!r})"
    )
    assert "margin-inline-end" not in button_tag.lower(), (
        "index.html : la balise ouvrante de #refresh-toggle ne doit pas contenir "
        f"margin-inline-end ({button_tag!r})"
    )
    assert "margin-inline-end" not in element.lower(), (
        "index.html : l'élément #refresh-toggle (jusqu'à </button>) ne doit pas "
        f"contenir margin-inline-end ({element!r})"
    )

    svg_tags = re.findall(r"<svg\b[^>]*>", element, re.IGNORECASE | re.DOTALL)
    assert svg_tags, "index.html : #refresh-toggle doit contenir une icône <svg>"
    assert any(
        (_html_attr(svg, "aria-hidden") or "").strip().lower() == "true"
        and "btn__icon" in (_html_attr(svg, "class") or "").split()
        for svg in svg_tags
    ), (
        "index.html : l'icône <svg> de #refresh-toggle doit porter "
        f"aria-hidden=\"true\" et la classe btn__icon (svg trouvés : {svg_tags!r})"
    )


# ---------------------------------------------------------------------------
# 2. Clés i18n de pause/reprise définies en fr, en et ar
# ---------------------------------------------------------------------------


def test_i18n_refresh_keys_defined_in_three_languages():
    raw_js = _read("js/app.js")
    code = _strip_js_comments(raw_js)

    i18n_match = re.search(r"\bconst\s+I18N\s*=\s*\{", code)
    assert i18n_match, "js/app.js : objet const I18N = { ... } introuvable"
    i18n_open = i18n_match.end() - 1
    i18n_close = _find_matching(code, i18n_open)
    assert i18n_close != -1, "js/app.js : accolade fermante de I18N introuvable"
    i18n_block = code[i18n_open + 1 : i18n_close]

    language_blocks: dict[str, str] = {}
    for lang in ("fr", "en", "ar"):
        lang_match = re.search(rf"(?<![\w-]){lang}\s*:\s*\{{", i18n_block)
        assert lang_match, f"js/app.js : bloc de langue {lang}: {{ ... }} introuvable dans I18N"
        lang_open = lang_match.end() - 1
        lang_close = _find_matching(i18n_block, lang_open)
        assert lang_close != -1, f"js/app.js : accolade fermante du bloc de langue {lang} introuvable"
        language_blocks[lang] = i18n_block[lang_open + 1 : lang_close]

    for key in REFRESH_KEYS:
        key_pattern = rf'"{re.escape(key)}"\s*:'
        occurrences = len(re.findall(key_pattern, code))
        assert occurrences == 3, (
            f"js/app.js : la clé \"{key}\" doit être définie exactement 3 fois "
            f"(fr, en, ar) hors commentaires, trouvé {occurrences}"
        )
        for lang, block in language_blocks.items():
            assert re.search(key_pattern, block), (
                f"js/app.js : la clé \"{key}\" est absente du bloc de langue {lang}"
            )


# ---------------------------------------------------------------------------
# 3. Persistance sessionStorage protégée par try/catch
# ---------------------------------------------------------------------------


def _try_body_intervals(code: str) -> list[tuple[int, int]]:
    """Intervalles [début, fin[ des corps de ``try { ... } catch ... { ... }``."""
    intervals: list[tuple[int, int]] = []
    for match in re.finditer(r"\btry\s*\{", code):
        open_brace = match.end() - 1
        close_brace = _find_matching(code, open_brace)
        if close_brace == -1:
            continue
        k = close_brace + 1
        while k < len(code) and code[k].isspace():
            k += 1
        catch_match = re.match(r"catch\b", code[k:])
        if not catch_match:
            continue
        k += len("catch")
        while k < len(code) and code[k].isspace():
            k += 1
        if k < len(code) and code[k] == "(":
            param_close = _find_matching(code, k, "(", ")")
            if param_close == -1:
                continue
            k = param_close + 1
            while k < len(code) and code[k].isspace():
                k += 1
        if k < len(code) and code[k] == "{":
            catch_close = _find_matching(code, k)
            if catch_close != -1:
                intervals.append((open_brace + 1, close_brace))
    return intervals


def test_session_storage_refresh_pause_access_guarded_by_try_catch():
    raw_js = _read("js/app.js")
    code = _strip_js_comments(raw_js)

    const_match = re.search(
        rf"""\bconst\s+REFRESH_PAUSE_KEY\s*=\s*["']{re.escape(STORAGE_LITERAL)}["']\s*;""",
        code,
    )
    assert const_match, (
        "js/app.js : constante REFRESH_PAUSE_KEY = "
        f"\"{STORAGE_LITERAL}\" introuvable"
    )

    try_intervals = _try_body_intervals(code)
    protected_calls: list[tuple[str, int, str]] = []
    for match in re.finditer(r"\bsessionStorage\s*\.\s*(getItem|setItem)\s*\(", code):
        kind = match.group(1)
        paren_open = code.find("(", match.start())
        paren_close = _find_matching(code, paren_open, "(", ")")
        assert paren_close != -1, (
            f"js/app.js : appel sessionStorage.{kind} non fermé ({match.group(0)!r})"
        )
        call_text = code[match.start() : paren_close + 1]
        references_key = "REFRESH_PAUSE_KEY" in call_text or re.search(
            rf"""["']{re.escape(STORAGE_LITERAL)}["']""", call_text
        )
        if references_key:
            protected_calls.append((kind, match.start(), call_text))

    for kind in ("getItem", "setItem"):
        relevant = [call for call in protected_calls if call[0] == kind]
        assert relevant, (
            f"js/app.js : aucun appel sessionStorage.{kind}(...)" 
            " référençant REFRESH_PAUSE_KEY ou la clé de pause"
        )
        for _, start, call_text in relevant:
            assert any(start_ < start < end_ for start_, end_ in try_intervals), (
                f"js/app.js : appel sessionStorage.{kind}(...) hors du corps d'un "
                f"try {{ ... }} suivi d'un catch {{ ... }} : {call_text}"
            )


# ---------------------------------------------------------------------------
# 4. setRefreshPaused : annulation des timers et reprise sans garde news
# ---------------------------------------------------------------------------


def _news_call_is_guarded_by_loaded_news(body: str, call_start: int) -> bool:
    """Vrai si ``state.loaded.news`` garde l'appel (même instruction ou bloc englobant)."""
    loaded_news = re.compile(r"\bstate\s*\.\s*loaded\s*\.\s*news\b")

    line_start = body.rfind("\n", 0, call_start) + 1
    if loaded_news.search(body[line_start:call_start]):
        return True

    statement_start = call_start - 1
    while statement_start >= 0 and body[statement_start] not in ";{}":
        statement_start -= 1
    if loaded_news.search(body[statement_start + 1 : call_start]):
        return True

    for open_brace, close_brace in _js_brace_pairs(body):
        if not (open_brace < call_start < close_brace):
            continue
        header_start = open_brace - 1
        while header_start >= 0 and body[header_start] not in ";{}":
            header_start -= 1
        if loaded_news.search(body[header_start + 1 : open_brace]):
            return True
    return False


def test_set_refresh_paused_cancels_timers_and_resumes_without_news_guard():
    raw_js = _read("js/app.js")
    code = _strip_js_comments(raw_js)
    _assert_analysis_helpers_self_check()

    functions = _find_functions_by_body(code, r"\brefreshPaused\s*=\s*paused\b")
    assert functions, (
        "js/app.js : aucune fonction dont le corps contient refreshPaused = paused "
        "n'a été trouvée (identification par le corps, pas par le nom)"
    )
    assert len(functions) == 1, (
        "js/app.js : une seule fonction doit contenir refreshPaused = paused, "
        f"trouvé : {[name for name, _ in functions]}"
    )
    function_name, body = functions[0]

    assert re.search(r"\bclearAllStandingsRetries\s*\(\s*\)", body), (
        f"js/app.js : le corps de la fonction de pause/reprise ({function_name}) "
        "doit appeler clearAllStandingsRetries()"
    )
    assert re.search(r"\bPOLL_TYPES\b", body), (
        f"js/app.js : le corps de la fonction de pause/reprise ({function_name}) "
        "doit contenir une référence à POLL_TYPES"
    )

    news_call_pattern = re.compile(r"""\brequestRefresh\s*\(\s*["']news["']""")
    news_calls = list(news_call_pattern.finditer(body))
    assert news_calls, (
        f"js/app.js : le corps de la fonction de pause/reprise ({function_name}) "
        "doit contenir un appel requestRefresh(\"news\", ...)"
    )
    for news_call in news_calls:
        assert not _news_call_is_guarded_by_loaded_news(body, news_call.start()), (
            f"js/app.js : dans la fonction de pause/reprise ({function_name}), "
            "l'appel requestRefresh(\"news\", ...) ne doit pas être gardé par "
            "state.loaded.news (ni condition englobante directe, ni condition "
            "sur la même instruction / le préfixe immédiat)"
        )


# ---------------------------------------------------------------------------
# 5. applyStaticI18n ignore #refresh-toggle avant d'écrire textContent
# ---------------------------------------------------------------------------


def test_apply_static_i18n_skips_refresh_toggle_before_text_content():
    raw_js = _read("js/app.js")
    code = _strip_js_comments(raw_js)

    body, _ = _extract_js_function(code, "applyStaticI18n")
    assert body is not None, "js/app.js : fonction applyStaticI18n() introuvable"

    loop_match = re.search(
        r"""document\s*\.\s*querySelectorAll\s*\(\s*["']\[data-i18n\]["']\s*\)\s*\.\s*forEach\s*\(""",
        body,
    )
    assert loop_match, (
        "js/app.js : applyStaticI18n doit parcourir "
        "document.querySelectorAll(\"[data-i18n]\").forEach(...)"
    )

    guard_match = re.search(
        r"""\bif\s*\(\s*node\s*\.\s*id\s*===\s*["']refresh-toggle["']\s*\)\s*(?:return|continue)\b""",
        body,
    )
    assert guard_match, (
        "js/app.js : applyStaticI18n doit contenir la garde "
        "if (node.id === \"refresh-toggle\") return; (ou continue;)"
    )

    text_match = re.search(r"\.\s*textContent\s*=", body)
    assert text_match, (
        "js/app.js : applyStaticI18n doit affecter .textContent (libellés data-i18n)"
    )
    assert loop_match.start() < guard_match.start() < text_match.start(), (
        "js/app.js : dans applyStaticI18n, la garde if (node.id === \"refresh-toggle\") "
        "doit se trouver entre la boucle [data-i18n] et la première affectation "
        f".textContent (boucle@{loop_match.start()}, garde@{guard_match.start()}, "
        f"textContent@{text_match.start()})"
    )


# ---------------------------------------------------------------------------
# 6. CSS : pas de suppression d'outline sans remplacement de focus visible
# ---------------------------------------------------------------------------


def _strip_css_comments(source: str) -> str:
    def repl(match: re.Match[str]) -> str:
        return "".join("\n" if ch == "\n" else " " for ch in match.group(0))

    return re.sub(r"/\*.*?\*/", repl, source, flags=re.DOTALL)


def _css_brace_pairs(css: str) -> list[tuple[int, int]]:
    pairs: list[tuple[int, int]] = []
    stack: list[int] = []
    i = 0
    n = len(css)
    while i < n:
        ch = css[i]
        if ch in "'\"":
            quote = ch
            i += 1
            while i < n:
                if css[i] == "\\":
                    i += 2
                    continue
                if css[i] == quote:
                    i += 1
                    break
                i += 1
            continue
        if ch == "{":
            stack.append(i)
        elif ch == "}":
            if stack:
                pairs.append((stack.pop(), i))
        i += 1
    return pairs


def _has_visible_focus_replacement(body: str) -> bool:
    decl_pattern = re.compile(
        r"(?<![\w-])(box-shadow|outline|border(?:-[a-z-]+)?)\s*:\s*([^;}]*)",
        re.IGNORECASE,
    )
    for match in decl_pattern.finditer(body):
        prop = match.group(1).lower()
        if prop.startswith("border") and "radius" in prop:
            continue
        value = re.sub(r"!important\s*$", "", match.group(2).strip(), flags=re.IGNORECASE)
        value = value.strip().lower()
        if not value or value == "none":
            continue
        if re.fullmatch(r"0+(?:\.0+)?(?:px|em|rem|%)?", value):
            continue
        return True
    return False


def test_css_no_outline_removal_without_visible_focus_replacement():
    raw_css = _read("css/style.css")
    css = _strip_css_comments(raw_css)
    pairs = _css_brace_pairs(css)

    offending_pattern = re.compile(
        r"(?<![\w-])outline\s*:\s*(?:none|0(?:px)?)\s*(?:!important\s*)?(?=\s*(?:;|}|$))",
        re.IGNORECASE,
    )

    problems: list[str] = []
    for match in offending_pattern.finditer(css):
        pos = match.start()
        line = css.count("\n", 0, pos) + 1
        enclosing = [
            (open_, close) for open_, close in pairs if open_ < pos < close
        ]
        if not enclosing:
            problems.append(
                f"ligne {line} : suppression d'outline hors règle CSS : {match.group(0)!r}"
            )
            continue
        open_, close = min(enclosing, key=lambda pair: pair[1] - pair[0])
        selector_start = open_ - 1
        while selector_start >= 0 and css[selector_start] not in "{};":
            selector_start -= 1
        selector = " ".join(css[selector_start + 1 : open_].split()) or "(sélecteur inconnu)"
        body = css[open_ + 1 : close]
        rel_start = match.start() - (open_ + 1)
        rel_end = match.end() - (open_ + 1)
        cleaned_body = (
            body[:rel_start]
            + " " * (rel_end - rel_start)
            + body[rel_end:]
        )
        if _has_visible_focus_replacement(cleaned_body):
            continue
        problems.append(
            f"ligne {line} : la règle « {selector} » contient {match.group(0).strip()!r} "
            "sans remplacement de focus visible (box-shadow, border ou outline non none/0) "
            "dans son corps"
        )

    assert not problems, (
        "css/style.css : suppression d'outline sans remplacement de focus visible "
        "(WCAG 2.4.7) :\n- " + "\n- ".join(problems)
    )
