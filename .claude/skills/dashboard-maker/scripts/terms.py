"""Dictionary lookup shared by the editor and the command line."""
import argparse
import json
import math
import re
import sys
import unicodedata
from collections import defaultdict
from functools import lru_cache

from htmldoc import read
from parts import ASSETS, catalog

WORDS = re.compile(r"[a-z0-9]+|[가-힣]+")
PARTICLE = re.compile(
    r"(으로부터|으로는|에서는|에게서|까지는|이라도|처럼|같이|보다|에서|에게|으로|만큼|"
    r"까지|부터|이랑|랑|하고|에는|에도|마다|끼리|과|와|은|는|이|가|을|를|에|도|만|의|로)$"
)
ENDING = re.compile(
    r"(겠습니다|겠어요|었으면|았으면|으면|습니다|는데|으며|으면서|는지|은지|았는지|었는지|"
    r"어요|아요|여요|세요|거나|다가|어서|아서|게요|을래요|볼래요|하기|기|고|게|는|다)$"
)
STOP = set(
    "있는 있어요 있었던 있나요 했던 해야 해요 해서 하면 하고 했다 하고싶어요 싶어요 "
    "주세요 줘요 줬으면 좋겠어요 하게 하는 있는지 있어 볼래요 보고 보이는 보기 보여 보여요 "
    "보여줘 보여주세요 줘 보는 볼 보게 보면 있게 어떻게 어떤 되게 되고 되는 된 더 좀 너무 그냥 "
    "것 걸 게 거 때 그 이 저 한 몇 하나 같이 같은 무슨 어디 어느 뭐 뭘 중 만 다시 "
    "알려 알려줘 알려주세요 알려주실래요 추천 부탁 말해 가르쳐 설명해 추천해줘 추천해주세요 부탁해 부탁해요 부탁합니다 말해줘 말해주세요 "
    "가르쳐줘 가르쳐주세요 궁금해 궁금해요 줄래 줄래요 주실래요 설명해줘 설명해주세요 "
    "also and for from in is of on or the to with a an".split()
)
GENERIC = set("그래프 차트 화면 부분 자리 이름 데이터 자료 값 내용 항목 표시 눈 한눈 위 아래 숫자 줄".split())
SINGLE = set("점 선 표 칸 띠 색 원 폭 길 줄 위 옆 안 값 수 말 판".split())
SYNONYMS = (
    "둥근 동그란 동그라미 원형 고리 링",
    "반달 반원 부채꼴",
    "기둥 막대 바",
    "띠 리본 밴드",
    "왼편 왼쪽 좌측",
    "오른편 오른쪽 우측",
    "위쪽 윗부분 상단 맨위 첫머리",
    "가운데 중앙 한복판",
    "아래쪽 아랫부분 하단",
    "간추림 요약 핵심 주요",
    "비중 비율 몫 구성 백분율",
    "추세 흐름 변화 움직임",
    "등수 순위 서열 랭킹",
    "이력 기록 일지 내역",
    "경고 주의 위험 이상",
    "알림 공지 소식 안내",
    "찾기 검색 조회",
    "분류 조건 거르기 필터",
    "울타리 한계 범위 경계",
    "바둑판 격자 모눈",
    "간판 현수막 배너",
    "딱지 스티커 배지 표지",
    "계기판 속도계 눈금판",
    "장부 엑셀 표 스프레드시트",
    "길찾기 경로 주소",
    "뼈대 틀 윤곽 골격",
    "목표 약속 기준",
    "머리말 제목 헤더",
    "소요 걸린 경과",
    "빈도 건수 몇건씩 횟수",
    "경로 순서 자취",

)


def words(text):
    return WORDS.findall(unicodedata.normalize("NFKC", text).casefold())


def key(text):
    return "".join(words(text))


def plain_words(text):
    tokens = words(text)
    return [
        PARTICLE.sub("", word) if len(word) > 1 else word
        for i, word in enumerate(tokens)
        if word not in STOP and not (i and tokens[i-1].isascii() and PARTICLE.fullmatch(word))
    ]


def word_forms(word):
    if word.isascii() or len(word) == 1:
        return {word}
    stems = {word}
    for pattern in (PARTICLE, ENDING):
        stem = pattern.sub("", word)
        if len(stem) >= 2 or stem in SINGLE:
            stems.add(stem)
    for stem in tuple(stems):
        # Open up a final ㄴ/ㄹ and undo ㅜ + 어 contraction.
        final = ord(stem[-1]) - ord("가")
        coda, vowel = final % 28, (final // 28) % 21
        if coda in (4, 8):
            stems.add(stem[:-1] + chr(ord(stem[-1]) - coda))
        if coda == 0 and vowel == 14:
            stems.add(stem[:-1] + chr(ord(stem[-1]) - 28))
    return stems


def terms_in(text):
    return [token for token in words(text)
            if token not in STOP and not token.isdecimal() and (len(token) > 1 or token in SINGLE)]


def compounds(tokens):
    return {left + right for a, b in zip(tokens, tokens[1:])
            if not (a.isascii() or b.isascii()) and 3 <= len(a + b) <= 10
            for left in word_forms(a) for right in word_forms(b)}


def grams(word):
    return {word[i:i + 2] for i in range(len(word) - 1)}


@lru_cache(maxsize=1)
def vocabulary():
    document = json.loads(read(ASSETS.parent / "dictionary.json"))
    return document["entries"]


@lru_cache(maxsize=1)
def by_id():
    return {entry["id"]: entry for entry in vocabulary()}


def aliases(entry):
    labels = list(entry["aliases"])
    for source in entry["sources"]:
        card = source["card"]
        labels.extend(alias["name"] if isinstance(alias, dict) else alias for alias in card["aka"])
    return list(dict.fromkeys(label for label in labels if label and label != entry["name"]))


def form(text):
    return key(text), "".join(plain_words(text))


@lru_cache(maxsize=2)
def index(parts_only):
    library = catalog()
    documents = []
    postings = defaultdict(dict)
    spaced = defaultdict(dict)
    phrases = defaultdict(dict)
    for entry in vocabulary():
        if parts_only and not (entry["parts"] or entry.get("variant_links")):
            continue
        doc = len(documents)
        documents.append(entry)
        names = [entry["id"], entry["name"], entry["subtitle"], *aliases(entry)]
        related, variants, libraries, everyday, when = [], [], [], [], []
        descriptions = [entry["meaning"]]
        for source in entry["sources"]:
            card = source["card"]
            names += [card["name"], *re.split(r"\s*[?/]\s*", card["subtitle"])]
            related += [str(item.get(k, "")) for group in ("kinds", "terms")
                        for item in card[group] for k in ("ko", "en")]
            libraries += [alias.get("where", "") for alias in card["aka"] if isinstance(alias, dict)]
            descriptions.append(card["desc"])
        for part in entry["parts"]:
            definition = library[part["kind"]]
            names += [part["kind"], part["name"], part["en"]]
            variants += [word for v in part["variants"] for word in (v["id"], v["name"])]
            everyday.extend(definition["everyday"])
            when.extend(v["when"] for v in definition["variants"])
            descriptions.append(definition["desc"])

        for values, weight, exact in (
            (names, 1.1, 34), (everyday, 1.2, 32), (variants, 1.0, 29),
            (when, .88, 0), (descriptions, .78, 0), (related, .72, 22), (libraries, .68, 20),
        ):
            for value in set(filter(None, values)):
                if exact:
                    for phrase in set(form(value)) - {""}:
                        phrases[phrase][doc] = max(exact, phrases[phrase].get(doc, 0))
                tokens = terms_in(value)
                for literal in set(tokens):
                    for stem in word_forms(literal):
                        strength = weight if stem == literal else weight * .88
                        postings[stem][doc] = max(strength, postings[stem].get(doc, 0))
                for phrase in compounds(tokens):
                    spaced[phrase][doc] = max(weight, spaced[phrase].get(doc, 0))

    by_gram = defaultdict(set)
    for word in postings:
        if not word.isascii():
            for gram in grams(word):
                by_gram[gram].add(word)
    return documents, postings, spaced, phrases, by_gram


SYNONYM_FORMS = defaultdict(set)
for group in SYNONYMS:
    forms = set().union(*(word_forms(word) for word in group.split()))
    for word in forms:
        SYNONYM_FORMS[word].update(forms - {word})


def rarity(word, postings, count):
    if word in GENERIC:
        return .45
    return 1 + math.log((count + 1) / (len(postings.get(word, ())) + 1))


def fuzzy_words(stem, by_gram):
    stem_grams = grams(stem)
    if stem.isascii() or not stem_grams:
        return
    for word in set().union(*(by_gram.get(gram, set()) for gram in stem_grams)):
        if word == stem:
            continue
        shared = len(stem_grams & grams(word))
        if stem in word or word in stem:
            yield word, .58 * min(len(stem), len(word)) / max(len(stem), len(word))
        elif shared >= 2:
            yield word, .52 * 2 * shared / (len(stem_grams) + len(grams(word)))


def relevance(query, parts_only):
    documents, postings, spaced, phrases, by_gram = index(parts_only)
    scores = defaultdict(float)
    evidence = defaultdict(float)
    anchored = set()
    coverage = defaultdict(float)
    strong_coverage = defaultdict(float)
    strong_tokens = defaultdict(int)
    exact = set()
    total = 0.0
    unknown = 0.0
    tokens = terms_in(query)
    unique = dict.fromkeys(tokens)
    meaningful = sum(literal not in GENERIC for literal in unique)
    for literal in unique:
        matches = {}
        strengths = {}
        for stem in word_forms(literal):
            strength = 1 if stem == literal else .88
            strengths[stem] = max(strength, strengths.get(stem, 0))
            for synonym in SYNONYM_FORMS.get(stem, ()):
                strengths[synonym] = max(.67, strengths.get(synonym, 0))
            for word, similarity in fuzzy_words(stem, by_gram):
                strengths[word] = max(strength * similarity, strengths.get(word, 0))

        known = [rarity(stem, postings, len(documents))
                 for stem in word_forms(literal) if stem in postings]
        weight_for_token = .45 if literal in GENERIC else min(3, max(known, default=2.5))
        total += weight_for_token
        if not known and literal not in GENERIC:
            unknown += weight_for_token
        covered = {}
        for word, similarity in strengths.items():
            weight = rarity(word, postings, len(documents))
            if literal in GENERIC:
                weight = min(weight, .45)
            for doc, field_weight in postings.get(word, {}).items():
                covered[doc] = max(covered.get(doc, 0), similarity)
                score = weight * similarity * field_weight
                matches[doc] = max(score, matches.get(doc, 0))
                if weight > .45 and similarity >= .67:
                    anchored.add(doc)
        for doc, score in matches.items():
            scores[doc] += score
            similarity = covered[doc]
            coverage[doc] += weight_for_token * similarity
            if similarity >= .67:
                strong_coverage[doc] += weight_for_token * similarity
                strong_tokens[doc] += literal not in GENERIC
            evidence[doc] = max(evidence[doc], score)

    compound_scores = {}
    single_forms = set().union(*(word_forms(word) for word in tokens))
    joined = compounds(tokens)
    for word in single_forms | joined:
        for doc, weight in spaced.get(word, {}).items():
            compound_scores[doc] = max(3 * weight, compound_scores.get(doc, 0))
            anchored.add(doc)
        if word in joined:
            for doc, weight in postings.get(word, {}).items():
                compound_scores[doc] = max(3 * weight, compound_scores.get(doc, 0))
                anchored.add(doc)
    for doc, score in compound_scores.items():
        scores[doc] += score
        evidence[doc] = max(evidence[doc], score)

    for phrase in set(form(query)) - {""}:
        for doc, bonus in phrases.get(phrase, {}).items():
            if bonus > 0:
                scores[doc] = max(scores[doc], bonus)
                evidence[doc] = max(evidence[doc], bonus)
                anchored.add(doc)
                exact.add(doc)

    if unknown > total * .85 and max(coverage.values(), default=0) < total * .12 and not exact:
        return []

    return [(score, doc not in exact and
             (doc not in anchored or score < 3.5 or strong_coverage[doc] < total * .55
              or strong_tokens[doc] < min(2, meaningful)), documents[doc])
            for doc, score in scores.items() if evidence[doc] >= .45]


def options(entry, query=""):
    queries = form(query)
    linked = {(part["kind"], part["variants"][0]["id"]):
              {"kind": part["kind"], "variant": part["variants"][0]["id"], "name": part["variants"][0]["name"]}
              for part in entry["parts"]}
    linked.update({(link["kind"], link["variant"]): link for link in entry.get("variant_links", [])})
    for part in entry["parts"]:
        matched = [v for v in part["variants"] if any(
            token and token in (key(v["name"]), key(v["id"])) for token in queries)]
        if matched:
            linked = {pair: link for pair, link in linked.items() if pair[0] != part["kind"]}
            for v in matched:
                linked[(part["kind"], v["id"])] = {"kind": part["kind"], "variant": v["id"], "name": v["name"]}
    return list(linked.values())


def summary(entry, query=""):
    return {"id": entry["id"], "name": entry["name"], "meaning": entry["meaning"],
            "parts": options(entry, query),
            "confusable": [{"id": item["id"], "name": item["name"]} for item in entry["confusable"]]}


def find(query, limit=5, parts_only=False):
    if limit <= 0:
        return []
    ranked = sorted(relevance(query, parts_only), key=lambda match: (-match[0], match[2]["name"]))
    results, kinds = [], set()
    suggestions = 0
    for _, similar, entry in ranked:
        if similar and suggestions >= 3:
            continue
        result = summary(entry, query)
        if parts_only:
            result["parts"] = [link for link in result["parts"] if link["kind"] not in kinds]
            if not result["parts"]:
                continue
            kinds.update(link["kind"] for link in result["parts"])
        if similar:
            result["match"] = "비슷한 것"
            suggestions += 1
        results.append(result)
        if len(results) >= limit:
            break
    return results


def card_label(kind):
    entry = by_id()[kind["term"]]
    english = kind["en"]
    same = aliases(entry)[:4]
    return {"name": f'{kind["name"]} ({english})', "aliases": same, "caution": entry["caution"],
            "confusable": entry["confusable"]}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="action", required=True)
    lookup = commands.add_parser("find")
    lookup.add_argument("words")
    lookup.add_argument("--limit", type=int, default=5)
    lookup.add_argument("--json", action="store_true")
    full = commands.add_parser("show")
    full.add_argument("id")
    args = parser.parse_args()
    if args.action == "show":
        entry = by_id().get(args.id)
        if entry is None:
            parser.error("이 용어 ID를 찾을 수 없어요.")
        print(json.dumps(entry, ensure_ascii=False, indent=2))
        return
    if args.limit < 1:
        parser.error("결과 수는 1 이상이어야 해요.")
    found = find(args.words, args.limit)
    if args.json:
        print(json.dumps(found, ensure_ascii=False, separators=(",", ":")))
        return
    for entry in found:
        details = [entry["name"], entry["meaning"]]
        if entry.get("match"):
            details.insert(0, entry["match"])
        if entry["parts"]:
            details.append(" / ".join(f'{p["kind"]}/{p["variant"]}' for p in entry["parts"]))
        if entry["confusable"]:
            details.append("헷갈리기 쉬운 말 " + ", ".join(item["name"] for item in entry["confusable"]))
        print(" · ".join(details))


if __name__ == "__main__":
    main()

