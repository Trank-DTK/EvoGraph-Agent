"""Optional embedding similarity for evidence retrieval.

Lexical scoring in ``evidence.tools`` stays the default and the fallback. When an
OpenAI-compatible ``/embeddings`` endpoint is configured, callers combine it
with the lexical rank; an unavailable endpoint never blocks retrieval.
"""
import math
import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WEIGHT = 100.0
DEFAULT_MIN_SIMILARITY = 0.35
BATCH = 32


class SemanticUnavailable(RuntimeError):
    """The embedding endpoint is unconfigured, unreachable or returned invalid data."""


def settings(env=None):
    if env is not None:
        return dict(env)
    return {**dotenv_values(ROOT / ".env", interpolate=False), **os.environ}


def profile(env=None):
    """Return (base_url, model, key) when a complete, local-safe profile exists."""
    env = settings(env)
    endpoint, name, key = (str(env.get("EMBEDDING_" + suffix) or "").strip()
                           for suffix in ("API_BASE_URL", "MODEL", "API_KEY"))
    url = urlsplit(endpoint)
    local = url.hostname in ("127.0.0.1", "::1", "localhost")
    if (not name or not url.hostname or url.username is not None or url.query or url.fragment
            or not (url.scheme == "https" or local and url.scheme == "http")
            or not (key or local)):
        return None
    return endpoint.rstrip("/"), name, key


class Embedder:
    """Minimal OpenAI-compatible embeddings client. Batches long payloads."""

    def __init__(self, base, model, key="", *, timeout=30.0, transport=None):
        self.base, self.model, self.key = base, model, key
        self.timeout = timeout
        self.transport = transport

    def embed(self, texts):
        if not texts:
            return []
        headers = {"Authorization": "Bearer " + self.key} if self.key else {}
        vectors = []
        for start in range(0, len(texts), BATCH):
            batch = texts[start:start + BATCH]
            try:
                with httpx.Client(trust_env=False, timeout=self.timeout, headers=headers,
                                  transport=self.transport) as client:
                    response = client.post(self.base + "/embeddings",
                                           json={"model": self.model, "input": batch})
                    response.raise_for_status()
                    body = response.json()
            except (httpx.HTTPError, ValueError, TypeError) as exc:
                raise SemanticUnavailable("embedding request failed") from None
            data = body.get("data") if isinstance(body, dict) else None
            if not isinstance(data, list) or len(data) != len(batch):
                raise SemanticUnavailable("embedding response is incomplete")
            if all(isinstance(item, dict) and isinstance(item.get("index"), int) for item in data):
                data = sorted(data, key=lambda item: item["index"])
            vectors.extend(self._vector(item) for item in data)
        return vectors

    @staticmethod
    def _vector(item):
        vector = item.get("embedding") if isinstance(item, dict) else None
        if (not isinstance(vector, list) or not vector
                or any(isinstance(value, bool) or not isinstance(value, (int, float))
                       or not math.isfinite(value) for value in vector)):
            raise SemanticUnavailable("embedding response is malformed")
        return [float(value) for value in vector]


class SemanticScorer:
    """Cosine similarity over an injected embedder with per-text vector caching."""

    def __init__(self, embedder, *, weight=DEFAULT_WEIGHT, min_similarity=DEFAULT_MIN_SIMILARITY):
        if weight < 0 or not 0 <= min_similarity <= 1:
            raise ValueError("权重应为非负数，阈值应在 0 至 1 之间")
        self.embedder = embedder
        self.weight = weight
        self.min_similarity = min_similarity
        self._cache = {}

    def _vectors(self, texts):
        unique = list(dict.fromkeys(texts))
        missing = [text for text in unique if text not in self._cache]
        if missing:
            vectors = self.embedder.embed(missing)
            if not isinstance(vectors, list) or len(vectors) != len(missing):
                raise SemanticUnavailable("embedding response is incomplete")
            width = None
            for text, vector in zip(missing, vectors):
                if isinstance(vector, (str, bytes)) or not hasattr(vector, "__len__") or not vector:
                    raise SemanticUnavailable("embedding response is malformed")
                values = []
                for value in vector:
                    if (isinstance(value, bool) or not isinstance(value, (int, float))
                            or not math.isfinite(value)):
                        raise SemanticUnavailable("embedding response is malformed")
                    values.append(float(value))
                width = width or len(values)
                if len(values) != width:
                    raise SemanticUnavailable("embedding dimensions differ")
                self._cache[text] = tuple(values)
        return [self._cache[text] for text in texts]

    def similarities(self, query, texts):
        if not texts:
            return []
        query_vectors = self.embedder.embed([query])
        if not isinstance(query_vectors, list) or len(query_vectors) != 1:
            raise SemanticUnavailable("embedding response is incomplete")
        query_vector = query_vectors[0]
        self._validate(query_vector)
        documents = self._vectors(texts)
        query_norm = math.sqrt(sum(value * value for value in query_vector))
        if not query_norm:
            raise SemanticUnavailable("embedding vector is empty")
        result = []
        for document in documents:
            if len(document) != len(query_vector):
                raise SemanticUnavailable("embedding dimensions differ")
            norm = math.sqrt(sum(value * value for value in document))
            if not norm:
                result.append(0.0)
                continue
            dot = sum(a * b for a, b in zip(query_vector, document))
            result.append(max(-1.0, min(1.0, dot / (query_norm * norm))))
        return result

    @staticmethod
    def _validate(vector):
        if (isinstance(vector, (str, bytes)) or not hasattr(vector, "__len__") or not vector
                or any(isinstance(value, bool) or not isinstance(value, (int, float))
                       or not math.isfinite(value) for value in vector)):
            raise SemanticUnavailable("embedding response is malformed")


def semantic_from_env(env=None):
    """Build a scorer from EMBEDDING_* variables, or None when not configured."""
    config = profile(env)
    return SemanticScorer(Embedder(*config)) if config else None
