from __future__ import annotations

import re
import threading
import unicodedata

import jieba

from app.core.constants import TOKENIZER_VERSION

_lock = threading.Lock()

STOPWORDS = frozenset(
    """
    的 了 吗 呢 吧 啊 呀 嘛 哇 哦 嗯 哎 哈 和 与 或 及 而 但 但是 并且
    在 是 我 你 他 她 它 们 这 那 就 也 都 还 很 又 被 把 从 对 给 让 向 往
    因为 所以 如果 那么 一个 没有 我们 你们 他们 她们 自己 什么 怎么 这个 那个
    就是 不是 可以 已经 还是 或者 以及 然后 因为 所以 的话 一下 一点 一种
    有 没 不 要 会 能 到 去 来 上 下 里 中 为 以 而 其 并 等 着 过 得
    a an the of and or to in on for is are was were be as at by from with it this that
    """.split()
)

URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
LATIN_RE = re.compile(r"[A-Za-z][A-Za-z']{1,}")
NOISE_RE = re.compile(r"^[\W_]+$", re.UNICODE)


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = URL_RE.sub(" ", text)
    return text


def tokenize(
    text: str,
    *,
    extra_stopwords: set[str] | None = None,
    user_words: list[str] | None = None,
    min_len: int = 2,
    filter_noise: bool = True,
) -> list[str]:
    stop = set(STOPWORDS)
    if extra_stopwords:
        stop.update(extra_stopwords)
    user = [word.strip() for word in (user_words or []) if word.strip()]
    user_set = set(user)
    normalized = normalize_text(text)
    with _lock:
        for word in user:
            jieba.add_word(word)
        pieces = jieba.lcut(normalized, cut_all=False)
    latin = [match.group(0) for match in LATIN_RE.finditer(normalized)]

    def accept(token: str) -> bool:
        if not token or token in stop:
            return False
        if filter_noise and (token.isdigit() or NOISE_RE.fullmatch(token)):
            return False
        if len(token) < min_len and token not in user_set:
            return False
        return True

    tokens: list[str] = []
    kept_latin: set[str] = set()
    for piece in pieces:
        token = piece.strip().lower()
        if not accept(token):
            continue
        tokens.append(token)
        if token.isascii() and token.isalpha():
            kept_latin.add(token)
    for word in latin:
        token = word.lower()
        if token in kept_latin or not accept(token):
            continue
        tokens.append(token)
    return tokens


def bigrams(tokens: list[str]) -> list[str]:
    return [f"{left}{right}" for left, right in zip(tokens, tokens[1:])]


def word_config_from_settings(values: dict[str, str]) -> dict:
    extra = {item.strip() for item in values.get("extra_stopwords", "").replace("，", ",").split(",") if item.strip()}
    extra.update(item.strip() for item in values.get("extra_stopwords", "").split() if item.strip())
    dictionary = [item.strip() for item in values.get("user_dict", "").splitlines() if item.strip()]
    return {
        "extra_stopwords": extra,
        "user_words": dictionary,
        "min_len": int(values.get("min_token_len") or 2),
        "filter_noise": values.get("filter_noise", "1") != "0",
        "tokenizer_version": TOKENIZER_VERSION,
    }
