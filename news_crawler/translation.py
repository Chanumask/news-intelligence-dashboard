from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlencode

import requests

try:
    from langdetect import DetectorFactory, LangDetectException, detect

    DetectorFactory.seed = 0
except ImportError:  # pragma: no cover - handled at runtime
    LangDetectException = Exception  # type: ignore[assignment]
    detect = None  # type: ignore[assignment]

MAX_TRANSLATION_CHARS = 1600
TRANSLATION_TIMEOUT_SECONDS = 8
TRANSLATE_ENDPOINT = "https://translate.googleapis.com/translate_a/single"
MYMEMORY_ENDPOINT = "https://api.mymemory.translated.net/get"
DETECTION_CLEANUP_REGEX = re.compile(r"<[^>]+>|https?://\S+|&[a-zA-Z]+;")

LANG_HINT_WORDS = {
    "de": {"und", "der", "die", "das", "nicht", "mit", "bei", "für", "krieg", "heute"},
    "fr": {"le", "la", "les", "des", "dans", "pour", "avec", "guerre", "direct"},
    "es": {"el", "la", "los", "las", "para", "con", "guerra", "hoy", "noticias"},
    "en": {"the", "and", "with", "from", "for", "said", "news", "live", "update"},
}


def _chunk_text(text: str, chunk_size: int = MAX_TRANSLATION_CHARS) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]

    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            cut = text.rfind(" ", start, end)
            if cut > start:
                end = cut
        chunks.append(text[start:end].strip())
        start = end
    return [chunk for chunk in chunks if chunk]


@dataclass
class Translator:
    cache: dict[tuple[str, str], str] = field(default_factory=dict)
    enabled: bool = field(default=False)
    translation_available: bool = field(default=True)
    translation_failures: int = field(default=0)

    def __post_init__(self) -> None:
        self.enabled = detect is not None

    def detect_language(self, text: str) -> str:
        text = DETECTION_CLEANUP_REGEX.sub(" ", text)
        text = re.sub(r"[^a-zA-ZÀ-ÿ\s]", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) < 20:
            return "und"
        if not self.enabled:
            return "und"
        try:
            return str(detect(text[:1500]))
        except LangDetectException:
            return self._guess_language(text)

    def _guess_language(self, text: str) -> str:
        lowered = text.lower()
        tokens = [token for token in lowered.split() if len(token) >= 2]
        if not tokens:
            return "und"
        scores = {
            language: sum(1 for token in tokens if token in hints)
            for language, hints in LANG_HINT_WORDS.items()
        }
        best_language, best_score = max(scores.items(), key=lambda item: item[1])
        if best_score >= 2:
            return best_language
        return "und"

    def translate_to_english(self, text: str, language: str) -> str:
        text = text.strip()
        if (
            not text
            or language in {"en", "und"}
            or not self.enabled
            or not self.translation_available
        ):
            return text

        key = (language, text)
        if key in self.cache:
            return self.cache[key]

        translated_chunks: list[str] = []
        try:
            for chunk in _chunk_text(text):
                translated_chunk = self._translate_chunk_google(chunk)
                if not translated_chunk or translated_chunk.strip() == chunk.strip():
                    translated_chunk = self._translate_chunk_mymemory(chunk, language)
                translated_chunks.append((translated_chunk or chunk).strip())
            translated = " ".join(part for part in translated_chunks if part).strip()
            self.translation_failures = 0
        except Exception:
            translated = text
            self.translation_failures += 1
            if self.translation_failures >= 3:
                self.translation_available = False

        self.cache[key] = translated
        return translated

    def _translate_chunk_google(self, chunk: str) -> str:
        params = {
            "client": "gtx",
            "sl": "auto",
            "tl": "en",
            "dt": "t",
            "q": chunk,
        }
        url = f"{TRANSLATE_ENDPOINT}?{urlencode(params)}"
        response = requests.get(url, timeout=TRANSLATION_TIMEOUT_SECONDS)
        response.raise_for_status()
        payload = response.json()
        return "".join(
            str(part[0]) for part in payload[0] if isinstance(part, list) and part
        ).strip()

    def _translate_chunk_mymemory(self, chunk: str, language: str) -> str:
        langpair = f"{language}|en"
        params = {"q": chunk, "langpair": langpair}
        response = requests.get(
            MYMEMORY_ENDPOINT, params=params, timeout=TRANSLATION_TIMEOUT_SECONDS
        )
        response.raise_for_status()
        payload = response.json()
        data = payload.get("responseData", {}) if isinstance(payload, dict) else {}
        translated = str(data.get("translatedText", "")).strip()
        return translated

    def translate_record(
        self,
        title: str,
        summary: str,
        content: str,
        fallback_language: str | None = None,
    ) -> tuple[str, str, str, str]:
        sample = " ".join(part for part in [title, summary, content] if part).strip()
        language = self.detect_language(sample)
        if language == "und":
            language = self._guess_language(sample)
        if language == "und" and fallback_language:
            language = fallback_language
        if language in {"en", "und"}:
            return language, title, summary, content

        merged = f"{title}\n\n{summary[:1200]}\n\n{content[:600]}"
        translated = self.translate_to_english(merged, language)
        parts = translated.split("\n\n")
        translated_title = parts[0].strip() if len(parts) > 0 else title
        translated_summary = parts[1].strip() if len(parts) > 1 else summary
        translated_content = parts[2].strip() if len(parts) > 2 else content
        return (
            language,
            translated_title or title,
            translated_summary or summary,
            translated_content or content,
        )
