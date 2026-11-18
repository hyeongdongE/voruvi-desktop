"""Vault 검색 — Vector DB 없이. df 가중 용어 겹침 (BM25 의 축소판).

## 왜 복제했는가

같은 기법이 `harness/context.py` 에 있다. 그런데 그 모듈은
`from . import memory, states, tasks` 로 harness 상태 DB 계층에 묶여 있다.
그것을 import 하면 **Vault 검색이 harness DB 가용성에 의존**하게 되고,
그것이 정확히 §56 (no hidden dependency) 이 금지하는 구조다.

이 저장소에 같은 판단이 이미 있다 — `company/cli.py:relax_encoding_errors` 는
`harness/cli.py` 에 같은 함수가 있는데도 "편의를 위해 경계를 열면 경계가
아니게 된다" 며 여섯 줄을 복제했다. 여기서도 같은 이유다.

## 왜 처음부터 vector DB 를 쓰지 않는가

지금 Vault 는 page 수십 장이다. 그 규모에서 embedding 은 측정된 문제를
해결하지 않고 필수 의존성만 늘린다 (stdlib-only 불변식도 깨진다).
실제 retrieval 실패를 측정한 뒤에 도입할 optional optimization 이다.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

#: 흔해서 변별력이 없는 말. 한국어 조사는 토크나이저가 함께 잘라낸다.
#: AI Company 도메인에서 모든 page 에 나오는 낱말을 함께 넣는다 — 넣지 않으면
#: "company", "provider" 가 순위를 지배한다.
STOPWORDS = frozenset(
    """
    the a an and or of to in for on with is are be do does not no it its this
    that as at by from 것 수 등 및 그 이 저 있다 한다 하는 에서 으로 하고 한
    파일 코드 작업 구현 추가 사용 확인 처리 내용 경우 때문 위해 통해
    """.split()
)

TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_-]+|[가-힣]{2,}")

#: 한국어 조사·어미를 떼는 **최소** 목록. 형태소 분석기가 없으므로
#: (stdlib-only) 접미사를 긴 것부터 하나만 떼고, 남은 길이가 2 미만이면
#: 떼지 않는다 — "차이" → "차" 같은 과분석을 막는다.
#:
#: 이것이 없으면 "작업은" 과 "작업", "검증이" 와 "검증" 이 서로 다른 용어가
#: 되어 검색과 모순 탐지가 조용히 실패한다. 실측으로 §17 의 예시
#: ("HIGH 작업은 항상 …필요하다" vs "HIGH risk 자체는 …아니다") 가
#: 겹침 0.17 로 임계값 아래였다.
#:
#: 완전하지 않다. 활용이 심한 동사는 놓친다 — 그래서 모순 탐지는 겹침
#: 하나에만 의존하지 않고 `conflict.py` 에서 변별력 있는 공통 용어를 함께 본다.
PARTICLES = (
    "으로서", "에서는", "으로는", "에게는", "이라는", "에서", "으로", "에게",
    "까지", "부터", "보다", "처럼", "이나", "라는", "에는", "과의", "와의",
    "하다", "한다", "했다", "하는", "하고", "된다", "됐다", "되는", "이다",
    "였다", "은", "는", "이", "가", "을", "를", "에", "의", "도", "만",
    "와", "과", "로",
)


def stem(token: str) -> str:
    if not token or not ("가" <= token[0] <= "힣"):
        return token
    for suffix in PARTICLES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 2:
            return token[: -len(suffix)]
    return token

#: 이 점수에 못 미치면 자리가 남아도 넣지 않는다. 상한보다 임계값이 중요하다 —
#: 상한만 두면 관련 없는 page 가 빈자리를 채우러 들어와 context 를 오염시킨다.
MIN_SCORE = 0.10


def tokenize(text: str) -> list[str]:
    tokens = [stem(t.lower()) for t in TOKEN.findall(text or "")]
    return [t for t in tokens if t not in STOPWORDS and len(t) > 1]


@dataclass
class Hit:
    note_id: str
    score: float
    title: str = ""
    type: str = ""
    summary: str = ""
    path: str = ""


class Scorer:
    """작은 코퍼스용 df 가중 겹침 점수. 외부 의존성 없음."""

    def __init__(self, documents: list[list[str]]) -> None:
        self.n = max(len(documents), 1)
        self.df: dict[str, int] = {}
        for doc in documents:
            for term in set(doc):
                self.df[term] = self.df.get(term, 0) + 1

    def weight(self, term: str) -> float:
        return math.log(1 + self.n / (1 + self.df.get(term, 0)))

    def rarity(self, term: str) -> float:
        """이 용어가 코퍼스의 몇 할에 나오는가 (0..1).

        `weight` 는 코퍼스 크기에 따라 절대값이 움직여서 **고정 임계값과 함께
        쓸 수 없다** — page 6장짜리 Vault 와 600장짜리 Vault 에서 같은 상수가
        다른 뜻이 된다. 변별력을 임계값으로 판정해야 하는 곳(모순 탐지)은
        크기에 무관한 이 비율을 쓴다.
        """
        return self.df.get(term, 0) / self.n

    def score(self, query: list[str], doc: list[str]) -> float:
        """질의 쪽 적중률과 문서 쪽 적중률의 평균.

        질의 길이로만 나누면 토큰이 적은 문서(짧은 제목, 경로)가 구조적으로
        불리해진다. 양쪽을 함께 보면 짧은 page 도 정당하게 평가된다.
        """
        if not query or not doc:
            return 0.0
        query_set, doc_set = set(query), set(doc)
        hit = sum(self.weight(t) for t in query_set if t in doc_set)
        query_total = sum(self.weight(t) for t in query_set) or 1.0
        doc_total = sum(self.weight(t) for t in doc_set) or 1.0
        return 0.5 * (hit / query_total) + 0.5 * (hit / doc_total)


def rank(query: str, documents: dict[str, str], *, limit: int = 8,
         min_score: float = MIN_SCORE) -> list[tuple[str, float]]:
    """`{key: text}` 를 질의에 대해 순위 매긴다. 임계값 아래는 버린다."""
    tokenized = {key: tokenize(text) for key, text in documents.items()}
    scorer = Scorer(list(tokenized.values()))
    terms = tokenize(query)
    ranked = []
    for key, doc in tokenized.items():
        value = scorer.score(terms, doc)
        if value >= min_score:
            ranked.append((key, round(value, 4)))
    ranked.sort(key=lambda pair: (-pair[1], pair[0]))
    return ranked[:limit]


def overlap(left: str, right: str) -> float:
    """두 글 조각의 주제 겹침 (0..1). 모순 탐지의 '같은 주제인가' 축."""
    a, b = set(tokenize(left)), set(tokenize(right))
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)

class SearchIndex:
    """Incremental term postings, with exactly the same scoring contract as rank().

    Only tokenization/postings are cached. The caller still applies current scope,
    provenance and version checks before supplying eligible documents.
    """
    def __init__(self):
        self.texts={}
        self.tokens={}
        self.postings={}

    def sync(self,documents):
        for key in list(self.texts):
            if key not in documents or self.texts[key]!=documents[key]:
                for term in self.tokens.pop(key):
                    self.postings[term].discard(key)
                    if not self.postings[term]:del self.postings[term]
                del self.texts[key]
        for key,text in documents.items():
            if key not in self.texts:
                self.texts[key]=text
                self.tokens[key]=set(tokenize(text))
                for term in self.tokens[key]:self.postings.setdefault(term,set()).add(key)

    def rank(self,query,documents,*,limit=8,min_score=MIN_SCORE):
        self.sync(documents)
        terms=set(tokenize(query));n=max(len(documents),1)
        candidates=set().union(*(self.postings.get(t,set()) for t in terms)) if terms else set()
        if min_score<=0:candidates=set(documents)
        weights={}
        def weight(term):
            if term not in weights:weights[term]=math.log(1+n/(1+len(self.postings.get(term,()))))
            return weights[term]
        query_total=sum(weight(t) for t in terms) or 1.0
        ranked=[]
        for key in candidates:
            doc=self.tokens[key]
            value=0.0
            if terms and doc:
                hit=sum(weight(t) for t in terms if t in doc)
                value=0.5*(hit/query_total+hit/(sum(weight(t) for t in doc) or 1.0))
            if value>=min_score:ranked.append((key,round(value,4)))
        ranked.sort(key=lambda pair:(-pair[1],pair[0]))
        return ranked[:limit]
