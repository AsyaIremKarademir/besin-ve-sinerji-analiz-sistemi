from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from difflib import get_close_matches

from besin_sinerji.data.models import LabelFunction, LabelIngredient
from besin_sinerji.text.normalize import fold, normalize_term, turkish_lower

CONTAINS = "contains"
MAY_CONTAIN = "may_contain"
POSSIBLE_TAGS = {
    "gluten_possible": ("gluten",),
    "soy_possible": ("soy",),
    "egg_possible": ("egg",),
    "milk_possible": ("milk", "lactose"),
    "fish_possible": ("fish",),
}
FREE_FROM = {
    "glutensiz": ("gluten", "gluten_possible"),
    "laktozsuz": ("lactose",),
    "sutsuz": ("milk", "lactose", "milk_possible"),
    "yumurtasiz": ("egg", "egg_possible"),
    "soyasiz": ("soy", "soy_possible"),
}
AMBIGUOUS_TERMS = {
    "fıstık": ("peanut", "tree_nut"),
    "kuruyemiş": ("peanut", "tree_nut"),
    "kuru yemiş": ("peanut", "tree_nut"),
}
GLUTEN_EXEMPT = ("glukoz şurubu", "glukoz", "maltodekstrin")
GLUTEN_EXEMPT_ORIGINS = ("buğday", "arpa")
GROUP_NAMES = ("baharat", "baharat çeşnisi", "baharat karışımı", "çeşni", "enzim")
FILLER_CUTOFF = 0.8
FILLER_MIN_LENGTH = 7
ORIGIN_HEADS = (
    (re.compile(r"\byag(?:lar|i|lari)?$"), "yagi"),
    (re.compile(r"\bnisasta(?:lar|si|lari)?$"), "nisastasi"),
    (re.compile(r"\bun(?:lar|u|lari)?$"), "unu"),
    (re.compile(r"\blesitin(?:ler|i|leri)?$"), "lesitini"),
)
FILLERS = frozenset(
    """
    ve veya ya da ile bu urun urunu urunun urunler urunleri urunlerle gida madde maddesi maddeleri bilesen
    iceren icerikli icerir icin gore en az cok minimum min maksimum max toplam miktar miktari miktarda miktarlarda
    oraninda orani eser iz g gr kg mg ml l adet organik dogal taze kuru kurutulmus kavrulmus cig pismis haslanmis rafine
    naturel sizma toz tozu halinde parca parcasi parcalari parcacik parcaciklari parcacikli dilim dilimleri ogutulmus
    cekilmis kirik butun tane taneleri rende rendesi rendelenmis pastorize sterilize uht homojenize konsantre
    konsantresi konsantreden sulandirilmis dondurulmus pure puresi ezme ezmesi oz ozu ozut ozutu ekstrakt ekstrakti
    ekstresi karisim karisimi karisik dolgu dolgusu kaplama kaplamasi kapli sos sosu krokan krokani modifiye hidrolize
    yuksek dusuk tam yagli yagsiz yarim az tuzsuz sekersiz katkisiz koruyucusuz bazli kaynakli elde edilen edilmis
    uretilen yapilan uretilmistir uretilmektedir islenmektedir paketlenmektedir paketlenmistir kullanilmistir
    tesis tesiste hat hatta ortam ortamda olarak diger cesitli alerjen alerjenler alerjik alerji uyari uyarisi bilgi
    bilgisi dikkat lutfen not icerik icindekiler isaretli belirtilen koyu yazilan bulunan bulunabilir
    degisen oranlarda dahil
    i ii iii iv v vi glutensizdir laktozsuzdur
    dir dur tir tur maks mak oran oranla kullanilan ek yagina acik siyah beyaz kirmizi sari yesil kahverengi mor
    yas sade aci tatli bol sadece yerli ithal sanayi citir kiyilmis kavrulmamis kabuksuz kabuklu ince kalin
    cozunebilir granul instant yapay kaliteli secilmis ozel cesidine gore oleik asitli koyulastirilmis yogunlastirilmis
    karamelize fermente isil islem gormus gorme pastorizasyon kismen kisimda yenilebilir gidada suda yagda damla
    kodlanmistir uzerine uzerinde uzerindedir paket ambalaj ambalaji kapak buyuk harfle harflerle yazilmistir
    bitkisel fazla cikolatadaki cikolatada maddedeki icerisinde icerisindeki dondurularak desen ozdes
    preparat preparati preparatlar preperat turev turevi turevleri mikrobiyal
    """.split()
)
BOUND_HEADS = frozenset({"unu", "sutu"})
PART_HEADS = frozenset(
    """
    suyu unu yagi lifi pulpu tohumu tohumlari cekirdegi cekirdekleri yapragi yapraklari kabugu kabuklari jolesi gevregi
    cesnisi koku nektari kirmasi eksisi izolati enzimi patlagi kirintisi kirintilari cicegi ici sapi filizi ruseymi posasi pulu
    """.split()
)
NON_ORIGIN_HEADS = frozenset({"nisastasi", "cayi"})
SUGGESTION_CUTOFF = 0.8

_HEADER = re.compile(r"\b(?:icindekiler|bilesenler\b|icerik(?:ler)?(?=\s*:))\s*:?")
_STOP = re.compile(
    r"(?:^|[.\n])\s*(?:besin degerleri|besin ogeleri|enerji ve besin|beslenme bilgi|ortalama enerji|saklama kosul|"
    r"son tuketim|tavsiye edilen|net miktar|net agirlik|net:|uretici|uretim yeri|uretim izin|parti no|mense|"
    r"isletme kayit|serin ve kuru|serin|(?:lutfen )?karistirarak|muhafaza|icilmeden|dogrudan gunes)"
    r"|[.\n,;)\]]\s*(?:uretim tarihi|tavsiye edilen|son kullanma|tett\b|parti no|(?:paket|ambalaj|kapak) uzerin|"
    r"enerji ve besin|besin ogeleri|100 (?:g|ml) icin)"
    r"|\benerji\s*(?:[(:]|\d|kj|kcal)|\bher 100 ?(?:g|ml)"
)
_TRACE_VERB = (
    r"icerebilir|bulunabilir|(?:icerme|bulunma)\w*\s+(?:ihtimal|risk|olasilig)\w*|islen(?:en|mekte|dig)\w*|"
    r"ayni\s+(?:uretim\s+)?(?:hat|tesis|ortam|makine|bant)\w*"
)
_FREE_VERB = (
    r"icermez|icermemektedir|bulunmaz|bulunmamaktadir|yoktur|"
    r"(?:kullanil|edil|eklen|katil)m(?:amis|emis)tir|(?:kullanil|edil|eklen|katil)m(?:az|ez)"
)
_CONTAINS_VERB = r"icerir|icermektedir|bulunur|bulunmaktadir|vardir"
_VERB = re.compile(rf"\b(?:(?P<trace>{_TRACE_VERB})|(?P<free>{_FREE_VERB})|(?P<contains>{_CONTAINS_VERB}))\b")
_TRACE_MARKER = re.compile(r"\b(?:eser|iz)\s+miktar\w*")
_DECLARATION = re.compile(r"\balerj\w*[^:.,;()]{0,25}:\s*([^.]*)")
_KEPT = re.compile(
    rf"\b(?:alerj\w*|(?:eser|iz)\s+miktar\w*)[^.]*?\b(?:{_TRACE_VERB}|{_CONTAINS_VERB})\b"
    rf"|\balerj\w*[^.\n]*|[^.\n]*\b(?:{_TRACE_VERB}|{_CONTAINS_VERB})\b"
)
_PERCENT = re.compile(r"%\s*\d+(?:[.,]\d+)?|\d+(?:[.,]\d+)?\s*%")
_HYPHEN_BREAK = re.compile(r"(?<=[^\W\d_])[-­]\s*\n\s*(?!ve\b)(?=[^\W\d_])")
_CODE_LIST = re.compile(r"(\b[eE]\s*-?\s*\d{3,4})\s*,(?=\d{3})")
_NOT_LETTER = re.compile(r"[\d\W_]+")
_SENTENCE_END = re.compile(r"(?:[iu]n[iu]z|m[iu]st[iu]r|m[ae]lidir|[ae]bilir|maktadir|mektedir)$")
_OPEN, _CLOSE = "([{", ")]}"


@dataclass(frozen=True)
class LabelMatch:
    name: str
    tags: dict[str, str] = field(default_factory=dict)
    ingredient: LabelIngredient | None = None
    inferred: bool = False


@dataclass(frozen=True)
class SegmentMatch:
    matches: tuple[LabelMatch, ...]
    classes: tuple[str, ...]
    unknown: tuple[str, ...]


@dataclass(frozen=True)
class LabelEntry:
    text: str
    name: str
    kind: str
    trace: bool = False
    declared: bool = False
    tags: dict[str, str] = field(default_factory=dict)
    ingredient: LabelIngredient | None = None
    role: str | None = None
    inferred: bool = False
    suggestion: str | None = None


@dataclass
class _Node:
    text: str
    kind: str
    parent: int | None


def _key(text: str) -> tuple[str, ...]:
    return tuple(fold(normalize_term(text)).split())


def _harden(stem: str) -> str:
    return stem[:-1] + {"b": "p", "g": "k", "d": "t"}.get(stem[-1], stem[-1]) if stem else stem


def _soften(stem: str) -> str:
    return stem[:-1] + {"p": "b", "k": "g", "t": "d"}.get(stem[-1], stem[-1]) if stem else stem


def _inflections(token: str) -> list[str]:
    stems: list[str] = []
    for suffixes in (("lari", "leri"), ("lar", "ler"), ("dan", "den", "tan", "ten"), ("nin", "nun"), ("li", "lu")):
        for suffix in suffixes:
            if token.endswith(suffix) and len(token) - len(suffix) >= 2:
                stems.append(token[: -len(suffix)])
    stems += [s[:-1] for s in stems if s.endswith("n") and len(s) > 3]
    stems += [s[:-3] for s in stems if s.endswith(("lar", "ler")) and len(s) > 5]
    forms = list(stems)
    for stem in stems:
        forms += [base + vowel for base in (stem, _soften(stem)) for vowel in "iu"]
        forms += [base + "s" + vowel for base in (stem,) for vowel in "iu"]
    return list(dict.fromkeys(forms))


def _possessed(token: str) -> list[str]:
    forms = []
    if token.endswith(("si", "su")) and len(token) > 4:
        forms.append(token[:-2])
    if token.endswith(("i", "u")) and len(token) > 2:
        forms += [token[:-1], _harden(token[:-1])]
    return forms


def _is_misspelled_filler(word: str) -> bool:
    key = fold(word)
    return len(key) >= FILLER_MIN_LENGTH and bool(get_close_matches(key, FILLERS, n=1, cutoff=FILLER_CUTOFF))


def _with_possible(tags: Iterable[str]) -> dict[str, str]:
    result = {tag: CONTAINS for tag in tags}
    for tag in list(result):
        for target in POSSIBLE_TAGS.get(tag, ()):
            result.setdefault(target, MAY_CONTAIN)
    return result


class LabelMatcher:
    def __init__(self, ingredients: Iterable[LabelIngredient], functions: Iterable[LabelFunction]) -> None:
        self._terms: dict[tuple[str, ...], LabelMatch] = {}
        self._names: dict[str, str] = {}
        self._classes = {_key(name): name for name in GROUP_NAMES}
        for function in functions:
            for term in (function.name, *function.aliases):
                self._classes[_key(term)] = function.name
        groups: dict[str, list[LabelIngredient]] = {}
        for item in ingredients:
            match = LabelMatch(item.name, _with_possible(item.tags), item)
            for term in (item.name, *item.aliases):
                self._add(term, match)
            if item.e_code:
                self._terms[_key(item.e_code)] = match
                base = re.match(r"E\d+[a-z]?", item.e_code).group()
                for code in {base, re.match(r"E\d+", base).group()} - {item.e_code}:
                    groups.setdefault(code, []).append(item)
        for code, items in groups.items():
            if _key(code) in self._terms:
                continue
            tags = tuple(dict.fromkeys(t for i in items for t in i.tags))
            group = replace(items[0], name=f"{code} (alt türü yazmıyor)", e_code=code, aliases=(), tags=tags)
            self._terms[_key(code)] = LabelMatch(group.name, _with_possible(tags), group)
        for term, tags in AMBIGUOUS_TERMS.items():
            self._add(term, LabelMatch(term, {tag: MAY_CONTAIN for tag in tags}))
        self._longest = max(len(k) for k in (*self._terms, *self._classes))

    def _add(self, term: str, match: LabelMatch) -> None:
        key = _key(term)
        if key not in self._terms:
            self._terms[key] = match
            self._names[" ".join(key)] = term

    def _lookup(self, gram: tuple[str, ...]) -> LabelMatch | str | None:
        for source in (self._classes, self._terms):
            if gram in source:
                return source[gram]
        for form in _inflections(gram[-1]):
            key = (*gram[:-1], form)
            for source in (self._classes, self._terms):
                if key in source:
                    return source[key]
        return None

    def _infer(self, token: str, after_match: bool) -> LabelMatch | None:
        if token in NON_ORIGIN_HEADS or (after_match and token in BOUND_HEADS):
            return None
        for form in _possessed(token):
            found = self._terms.get((form,))
            if found:
                tags = {tag: MAY_CONTAIN for tag in found.tags}
                return LabelMatch(found.name, tags, found.ingredient, inferred=True)
        return None

    def match(self, text: str, parent: str = "") -> SegmentMatch:
        words = normalize_term(text).split()
        tokens = tuple(fold(w) for w in words)
        head = " ".join(_key(parent))
        for pattern, suffix in ORIGIN_HEADS:
            if tokens and head and pattern.search(head):
                found = self._terms.get((*(t for t in tokens if t not in FILLERS), suffix))
                if found:
                    return SegmentMatch((found,), (), ())
        matches: list[LabelMatch] = []
        classes: list[str] = []
        unknown: list[list[str]] = []
        free: set[str] = set()
        i = 0
        last_match_end = last_unknown_end = -1
        while i < len(tokens):
            if tokens[i] in FREE_FROM:
                free.update(FREE_FROM[tokens[i]])
                i += 1
                continue
            for n in range(min(self._longest, len(tokens) - i), 0, -1):
                found = self._lookup(tokens[i : i + n])
                if found is not None:
                    break
            if found is None:
                token = tokens[i]
                n = 1
                code = token == "e" and tokens[i + 1 : i + 2] and tokens[i + 1].isdigit() and len(tokens[i + 1]) > 2
                skipped = token in FILLERS or (len(token) == 1 and not code) or token.isdigit() or token.endswith(("siz", "suz"))
                if skipped or (token in PART_HEADS and last_match_end == i):
                    if not skipped:
                        last_match_end = i + 1
                    i += 1
                    continue
                found = self._infer(token, last_match_end == i)
                if found is None:
                    if last_unknown_end == i:
                        unknown[-1].append(words[i])
                    else:
                        unknown.append([words[i]])
                    last_unknown_end = i + 1
            if isinstance(found, str):
                classes.append(found)
            elif found is not None:
                matches.append(found)
                last_match_end = i + n
            i += n
        if matches or classes:
            unknown = [kept for u in unknown if (kept := [w for w in u if not _is_misspelled_filler(w)])]
        if free:
            matches = [
                replace(m, tags={t: MAY_CONTAIN if t in free else c for t, c in m.tags.items()}) for m in matches
            ]
        return SegmentMatch(tuple(matches), tuple(classes), tuple(" ".join(u) for u in unknown))

    def suggest(self, text: str) -> str | None:
        key = " ".join(_key(text))
        if len(key) < 4:
            return None
        found = get_close_matches(key, self._names, n=1, cutoff=SUGGESTION_CUTOFF)
        return self._names[found[0]] if found else None

    def is_allergenic(self, text: str) -> bool:
        result = self.match(text)
        return bool(result.matches) and all(
            any(t in ALLERGEN_TAGS or t in POSSIBLE_TAGS for t in m.tags) for m in result.matches
        )


ALLERGEN_TAGS = frozenset(
    "gluten milk lactose egg soy peanut tree_nut fish shellfish mollusc sesame mustard celery lupin sulfite".split()
)


def _folded(text: str) -> str:
    return fold(turkish_lower(text))


def _select_sections(text: str) -> str:
    folded = _folded(text)
    header = _HEADER.search(folded)
    start = header.end() if header else 0
    stop = _STOP.search(folded, start)
    end = stop.start() if stop else len(text)
    if not text[start:end].strip():
        return text
    kept = []
    for low, high in ((0, header.start() if header else 0), (end, len(text))):
        kept += [text[low + m.start() : low + m.end()].strip() for m in _KEPT.finditer(folded[low:high])]
    return ". ".join([text[start:end].strip(), *kept])


def _join_lines(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) > 1 and not re.search(r"[,;]", text):
        return ", ".join(lines)
    joined = ""
    for line in lines:
        closed = joined and joined[-1] not in ",;:.(["
        separator = ". " if closed and line[0].isupper() and _VERB.search(_folded(line)) else " "
        joined += (separator if joined else "") + line
    return joined


def _clean(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = _select_sections(_HYPHEN_BREAK.sub("", text))
    text = _CODE_LIST.sub(r"\1, E", _join_lines(text))
    return re.sub(r"[*†‡®™]", " ", _PERCENT.sub(" ", text)).strip()


def _is_separator(text: str, i: int) -> bool:
    char = text[i]
    if char in ";•·|":
        return True
    if char not in ",.":
        return False
    return not (0 < i < len(text) - 1 and text[i - 1].isdigit() and text[i + 1].isdigit())


def _chunk_start(text: str, verb_start: int, previous_end: int) -> int:
    depth = 0
    for i in range(verb_start - 1, previous_end - 1, -1):
        if text[i] in _CLOSE:
            depth += 1
        elif text[i] in _OPEN:
            if depth == 0:
                return i + 1
            depth -= 1
        elif depth == 0 and (text[i] == ":" or (text[i] == "." and _is_separator(text, i))):
            return i + 1
    return previous_end


def _has_items(text: str) -> bool:
    return any(t not in FILLERS and not t.isdigit() for t in _key(text))


def _statement_kinds(text: str, matcher: LabelMatcher) -> list[str]:
    folded = _folded(text)
    kinds = ["ingredient"] * len(text)
    previous_end = 0
    for declaration in _DECLARATION.finditer(folded):
        start, end = declaration.span(1)
        kinds[start:end] = ["declared"] * (end - start)
    for verb in _VERB.finditer(folded):
        kind = verb.lastgroup
        start = _chunk_start(text, verb.start(), previous_end)
        chunk = text[start : verb.start()]
        marker = _TRACE_MARKER.search(folded, start, verb.start())
        kinds[verb.start() : verb.end()] = ["skip"] * (verb.end() - verb.start())
        previous_end = verb.end()
        kind = "trace" if marker else "declared" if kind == "contains" else kind
        if marker and _has_items(text[marker.end() : verb.start()]):
            span = marker.start()
        else:
            pieces = [p for p in re.split(r"[,;()\[\]]", chunk) if _has_items(p)]
            if start > 0 and pieces and all(matcher.is_allergenic(p) for p in pieces):
                span = start
            elif kind == "declared":
                continue
            else:
                span = start + max(chunk.rfind(c) for c in ",;") + 1
        kinds[span : verb.start()] = [kind] * (verb.start() - span)
    return kinds


def _segments(text: str, kinds: list[str]) -> list[_Node]:
    nodes: list[_Node] = []
    stack: list[int | None] = []
    colon: int | None = None
    buffer = ""
    kind = "ingredient"
    last: int | None = None

    def flush() -> None:
        nonlocal buffer, last
        if _NOT_LETTER.sub("", buffer) and kind not in ("skip", "free"):
            parent = colon if colon is not None else stack[-1] if stack else None
            nodes.append(_Node(" ".join(buffer.split()), kind, parent))
            last = len(nodes) - 1
        buffer = ""

    for i, char in enumerate(text):
        if kinds[i] != kind:
            flush()
            kind = kinds[i]
        if char in _OPEN:
            before = len(nodes)
            flush()
            stack.append(last if len(nodes) > before or last is not None else None)
            colon = None
        elif char in _CLOSE:
            flush()
            colon = None
            if stack:
                last = stack.pop()
        elif char == ":":
            before = len(nodes)
            flush()
            colon = last if len(nodes) > before else None
        elif _is_separator(text, i):
            flush()
            colon = None
            last = None
        else:
            buffer += char
    flush()
    return nodes


def parse_label(text: str, matcher: LabelMatcher) -> list[LabelEntry]:
    text = _clean(text)
    nodes = _segments(text, _statement_kinds(text, matcher))
    found = [matcher.match(n.text, nodes[n.parent].text if n.parent is not None else "") for n in nodes]
    children: dict[int, list[int]] = {}
    for i, node in enumerate(nodes):
        if node.parent is not None:
            children.setdefault(node.parent, []).append(i)
    entries: list[LabelEntry] = []
    for i, (node, result) in enumerate(zip(nodes, found)):
        trace = node.kind == "trace"
        declared = node.kind == "declared"
        inner = [found[c] for c in children.get(i, ())]
        origins = [r for r in inner if r.matches or r.unknown]
        resolved = bool(origins) and not any(r.unknown for r in origins)
        parent = found[node.parent] if node.parent is not None else None
        roles = [c for c in result.classes or (parent.classes if parent else ()) if c not in GROUP_NAMES]
        labels_parent = parent is not None and bool(parent.matches or parent.unknown)
        carried = parent is not None and any(m.name in GLUTEN_EXEMPT for m in parent.matches)
        for match in result.matches:
            tags = dict(match.tags)
            if resolved:
                for possible in [t for t in tags if t in POSSIBLE_TAGS]:
                    tags.pop(possible)
                    for target in POSSIBLE_TAGS[possible]:
                        if tags.get(target) == MAY_CONTAIN:
                            tags.pop(target)
            if carried and match.name in GLUTEN_EXEMPT_ORIGINS:
                tags.pop("gluten", None)
            if trace or declared:
                tags = {tag: MAY_CONTAIN if trace else c for tag, c in tags.items() if tag in ALLERGEN_TAGS}
            entries.append(
                LabelEntry(
                    node.text,
                    match.name,
                    "ingredient",
                    trace,
                    declared,
                    tags,
                    match.ingredient,
                    roles[0] if roles else None,
                    match.inferred,
                )
            )
        if trace or declared:
            continue
        if result.classes and not result.matches and not result.unknown and not origins and not labels_parent:
            entries.append(LabelEntry(node.text, result.classes[0], "class"))
        if not result.matches and not result.classes and _is_sentence(node.text):
            continue
        for name in result.unknown:
            whole = node.text if not result.matches and not result.classes and len(result.unknown) == 1 else name
            entries.append(
                LabelEntry(node.text, whole, "unknown", role=roles[0] if roles else None, suggestion=matcher.suggest(whole))
            )
    return _unique(entries)


def _is_sentence(text: str) -> bool:
    words = _key(text)
    return len(words) > 1 and bool(_SENTENCE_END.search(words[-1]))


def _unique(entries: Iterable[LabelEntry]) -> list[LabelEntry]:
    result: dict[tuple, LabelEntry] = {}
    for entry in entries:
        key = (entry.name, entry.kind, entry.trace, entry.declared, entry.inferred)
        if key not in result:
            result[key] = entry
            continue
        tags = dict(result[key].tags)
        for tag, certainty in entry.tags.items():
            if certainty == CONTAINS or tag not in tags:
                tags[tag] = certainty
        result[key] = replace(result[key], tags=tags)
    return list(result.values())
