"""Hybrid retrieval tests. No network, model or credentials are used."""
import json
import unittest

import httpx

from evidence.semantic import (Embedder, SemanticScorer, SemanticUnavailable,
                               profile, semantic_from_env)
from evidence.tools import EvidenceTools


def record(eid, asset_id, excerpt, *, role="document", fields=None, locator=None,
           status="fixture_checked", version="v1"):
    return dict(evidence_id=eid, asset_id=asset_id, asset_version=version, role=role,
                excerpt=excerpt, fields=fields or {}, locator=locator or {"section": "s"},
                dataset="fixture", review_status=status)


def bundle(*records):
    return dict(dataset="fixture", aliases={},
                active_versions={r["asset_id"]: r["asset_version"] for r in records},
                evidence=list(records))


class FakeEmbedder:
    """Deterministic vectors from substring rules. Records what it was asked to embed."""

    def __init__(self, mapping, default=(0.0, 1.0), fail=False):
        self.mapping = mapping
        self.default = default
        self.fail = fail
        self.calls = []

    def embed(self, texts):
        self.calls.append(list(texts))
        if self.fail:
            raise SemanticUnavailable("offline")
        vectors = []
        for text in texts:
            upper = text.upper()
            for needle, vector in self.mapping.items():
                if needle.upper() in upper:
                    vectors.append(list(vector))
                    break
            else:
                vectors.append(list(self.default))
        return vectors


class ProfileTests(unittest.TestCase):
    def test_complete_profiles(self):
        env = {"EMBEDDING_API_BASE_URL": "https://example.test/v1/", "EMBEDDING_API_KEY": "k",
               "EMBEDDING_MODEL": "m"}
        self.assertEqual(profile(env), ("https://example.test/v1", "m", "k"))
        local = {"EMBEDDING_API_BASE_URL": "http://127.0.0.1:8080/v1", "EMBEDDING_MODEL": "m"}
        self.assertEqual(profile(local), ("http://127.0.0.1:8080/v1", "m", ""))

    def test_rejects_incomplete_or_unsafe_profiles(self):
        base = {"EMBEDDING_API_BASE_URL": "https://example.test/v1", "EMBEDDING_API_KEY": "k",
                "EMBEDDING_MODEL": "m"}
        for key, value in (("EMBEDDING_MODEL", ""), ("EMBEDDING_API_KEY", ""),
                           ("EMBEDDING_API_BASE_URL", "http://example.test/v1"),
                           ("EMBEDDING_API_BASE_URL", "https://user:pass@example.test/v1"),
                           ("EMBEDDING_API_BASE_URL", "https://example.test/v1?x=1")):
            self.assertIsNone(profile(dict(base, **{key: value})))
        self.assertIsNone(semantic_from_env({}))

    def test_scorer_from_env(self):
        env = {"EMBEDDING_API_BASE_URL": "https://example.test/v1", "EMBEDDING_API_KEY": "k",
               "EMBEDDING_MODEL": "m"}
        scorer = semantic_from_env(env)
        self.assertIsInstance(scorer, SemanticScorer)
        self.assertEqual((scorer.embedder.base, scorer.embedder.model, scorer.embedder.key),
                         ("https://example.test/v1", "m", "k"))


class EmbedderTests(unittest.TestCase):
    def test_request_shape_and_index_order(self):
        seen = []

        def handler(request):
            payload = json.loads(request.content)
            seen.append((str(request.url), request.headers.get("authorization"), payload))
            data = [{"index": i, "embedding": [float(i), 1.0]}
                    for i in reversed(range(len(payload["input"])))]
            return httpx.Response(200, json={"data": data})

        embedder = Embedder("https://example.test/v1", "m", "k",
                            transport=httpx.MockTransport(handler))
        self.assertEqual(embedder.embed(["a", "b"]), [[0.0, 1.0], [1.0, 1.0]])
        self.assertEqual(seen[0][0], "https://example.test/v1/embeddings")
        self.assertEqual(seen[0][1], "Bearer k")
        self.assertEqual(seen[0][2], {"model": "m", "input": ["a", "b"]})

    def test_errors_are_unavailable(self):
        def failure(request):
            return httpx.Response(500, json={"error": "no"})

        embedder = Embedder("https://example.test/v1", "m", "k",
                            transport=httpx.MockTransport(failure))
        with self.assertRaises(SemanticUnavailable):
            embedder.embed(["a"])
        for data in ({"data": []}, {"data": [{"embedding": []}]},
                     {"data": [{"embedding": ["x"]}]}):
            def malformed(request, data=data):
                return httpx.Response(200, json=data)
            embedder = Embedder("https://example.test/v1", "m", "k",
                                transport=httpx.MockTransport(malformed))
            with self.assertRaises(SemanticUnavailable):
                embedder.embed(["a"])

    def test_batching(self):
        calls = []

        def handler(request):
            payload = json.loads(request.content)
            calls.append(len(payload["input"]))
            return httpx.Response(200, json={"data": [
                {"index": i, "embedding": [1.0]} for i in range(len(payload["input"]))]})

        embedder = Embedder("https://example.test/v1", "m", "k",
                            transport=httpx.MockTransport(handler))
        self.assertEqual(len(embedder.embed(["t"] * 33)), 33)
        self.assertEqual(calls, [32, 1])


class ScorerTests(unittest.TestCase):
    def test_cache_and_cosine(self):
        embedder = FakeEmbedder({"query": [1.0, 0.0], "doc": [1.0, 0.0], "other": [0.0, 1.0]})
        scorer = SemanticScorer(embedder)
        first = scorer.similarities("query", ["doc", "other", "doc"])
        self.assertEqual(first, [1.0, 0.0, 1.0])
        scorer.similarities("query", ["doc", "other"])
        # Document vectors are cached; the query is embedded once per call.
        self.assertEqual([len(call) for call in embedder.calls], [1, 2, 1])

    def test_invalid_vectors(self):
        class Bad:
            def __init__(self, vectors):
                self.vectors = vectors

            def embed(self, texts):
                return self.vectors

        for vectors in ([[]], [[1.0], [1.0, 2.0]], [[1.0]], "not a list"):
            scorer = SemanticScorer(Bad(vectors))
            with self.assertRaises(SemanticUnavailable):
                scorer.similarities("q", ["a", "b"])
        scorer = SemanticScorer(FakeEmbedder({}, default=(0.0, 0.0)))
        with self.assertRaises(SemanticUnavailable):
            scorer.similarities("q", ["a"])

    def test_scorer_validates_parameters(self):
        with self.assertRaises(ValueError):
            SemanticScorer(FakeEmbedder({}), weight=-1)
        with self.assertRaises(ValueError):
            SemanticScorer(FakeEmbedder({}), min_similarity=1.5)


class HybridRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.records = [
            record("e1", "D1", "motor temperature is high"),
            record("e2", "D2", "thermal protection relay"),
        ]
        self.mapping = {"thermal protection": [1.0, 0.0],
                        "motor temperature": [0.99, 0.1],
                        "thermal protection relay": [0.95, 0.3]}

    def tools(self, **kwargs):
        return EvidenceTools(bundle(*self.records), semantic=SemanticScorer(FakeEmbedder(self.mapping, **kwargs)))

    def test_lexical_only_is_default(self):
        found = EvidenceTools(bundle(*self.records)).search_documents("thermal protection")
        self.assertEqual([e["asset_id"] for e in found["evidence"]], ["D2"])
        self.assertEqual(found["data"][0]["score"], 118)

    def test_semantic_recalls_unseen_wording(self):
        found = self.tools().search_documents("thermal protection")
        self.assertEqual([e["asset_id"] for e in found["evidence"]], ["D2", "D1"])
        self.assertEqual(found["warnings"], [])
        self.assertGreater(found["data"][1]["score"], 0)

    def test_scope_filters_still_apply(self):
        found = self.tools().search_documents("thermal protection", asset_ids=["D1"])
        self.assertEqual([e["asset_id"] for e in found["evidence"]], ["D1"])
        self.assertFalse(self.tools().search_documents("thermal protection", roles=[])["evidence"])

    def test_low_similarity_is_not_recalled(self):
        tools = self.tools()
        tools.semantic.embedder.mapping = {"thermal protection": [1.0, 0.0],
                                           "motor temperature": [0.1, 0.99],
                                           "thermal protection relay": [1.0, 0.0]}
        found = tools.search_documents("thermal protection")
        self.assertEqual([e["asset_id"] for e in found["evidence"]], ["D2"])

    def test_failure_falls_back_with_warning(self):
        tools = EvidenceTools(bundle(*self.records),
                              semantic=SemanticScorer(FakeEmbedder(self.mapping, fail=True)))
        found = tools.search_documents("thermal protection")
        self.assertEqual([e["asset_id"] for e in found["evidence"]], ["D2"])
        self.assertIn("语义检索不可用，已退回关键词检索", found["warnings"])

    def test_faultcase_semantic_symptom_recall(self):
        faults = bundle(
            record("f1", "F1", "motor temperature is high", role="fault",
                   fields={"device": "P-01", "symptom": "motor temperature is high"}),
            record("f2", "F2", "thermal protection relay", role="fault",
                   fields={"device": "P-02", "symptom": "thermal protection relay"}),
        )
        mapping = self.mapping
        lexical = EvidenceTools(faults).search_faultcase(symptom="thermal protection")
        self.assertEqual([e["asset_id"] for e in lexical["evidence"]], ["F2"])
        found = EvidenceTools(faults, semantic=SemanticScorer(FakeEmbedder(mapping))).search_faultcase(
            symptom="thermal protection")
        self.assertEqual([e["asset_id"] for e in found["evidence"]], ["F2", "F1"])
        self.assertIn("symptom", found["data"][1]["similarities"])
        self.assertIn("历史记录仅用于召回，不能证明本次适配", found["warnings"])


if __name__ == "__main__":
    unittest.main()
