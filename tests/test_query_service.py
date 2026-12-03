"""Tests for the query service, against an in-memory Qdrant.

The points carry the payload the embedder writes in production, so these tests
also hold the contract between the embedder and the query path: a chunk is
found by its `podcast` and `episode_id`, and its `text` is what comes back.
"""

import asyncio
from typing import Any

import pytest
from llama_index.core import MockEmbedding, VectorStoreIndex
from llama_index.core.schema import NodeWithScore
from llama_index.vector_stores.qdrant import QdrantVectorStore
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

from src.query.config import QueryConfig
from src.query.service import PodcastQueryService

COLLECTION = "test_episodes"
DIMENSIONS = 4

# (podcast, episode number): numbers restart in each podcast.
CHUNKS = [("Show A", 1), ("Show A", 2), ("Show A", 3), ("Show B", 1), ("Show B", 2)]


class RecordingReranker:
    """Stand-in for the Cohere reranker: keeps the first `top_n` chunks."""

    def __init__(self, top_n: int = 10) -> None:
        self.top_n = top_n
        self.questions: list[str | None] = []

    def postprocess_nodes(
        self, nodes: list[NodeWithScore], query_str: str | None = None
    ) -> list[NodeWithScore]:
        self.questions.append(query_str)
        return nodes[: self.top_n]


def _config(**overrides: Any) -> QueryConfig:
    """A config with no API key, whatever the developer's environment holds."""
    values = {"voyage_api_key": None, "cohere_api_key": None, **overrides}
    return QueryConfig(**values)


async def _build_index() -> VectorStoreIndex:
    client = AsyncQdrantClient(location=":memory:")
    await client.create_collection(
        COLLECTION,
        vectors_config=VectorParams(size=DIMENSIONS, distance=Distance.COSINE),
    )
    points = [
        PointStruct(
            id=position,
            vector=[0.5] * DIMENSIONS,
            payload={
                "podcast": podcast,
                "episode_id": episode_id,
                "title": f"Titre {episode_id}",
                "db_uuid": f"uuid-{position}",
                "dimensions": DIMENSIONS,
                "publication_date": "2024-01-01T00:00:00+00:00",
                "chunk_index": 0,
                "total_chunks": 1,
                "text": f"Contenu de {podcast} numéro {episode_id}",
            },
        )
        for position, (podcast, episode_id) in enumerate(CHUNKS, start=1)
    ]
    await client.upsert(COLLECTION, points)
    store = QdrantVectorStore(aclient=client, collection_name=COLLECTION)
    return VectorStoreIndex.from_vector_store(
        store, embed_model=MockEmbedding(embed_dim=DIMENSIONS)
    )


def _ask(reranker: RecordingReranker | None = None, **query: Any) -> str:
    """Build a service on a fresh index and run one query."""

    async def run() -> str:
        service = PodcastQueryService(
            _config(),
            index=await _build_index(),
            reranker=reranker or RecordingReranker(),
        )
        return await service.query(**query)

    return asyncio.run(run())


def test_answer_carries_the_chunk_text_and_its_episode() -> None:
    answer = _ask(question="Linux ?", podcast="Show B", episode_number=2)

    assert "## Sources (1 résultats)" in answer
    assert "### [Show B] Épisode 2: Titre 2" in answer
    assert "Contenu de Show B numéro 2" in answer
    assert "**Date:** 2024-01-01T00:00:00+00:00" in answer


def test_search_without_podcast_covers_every_podcast() -> None:
    answer = _ask(question="Linux ?")

    assert "## Sources (5 résultats)" in answer
    assert "[Show A]" in answer and "[Show B]" in answer


def test_podcast_filter_keeps_only_that_podcast() -> None:
    answer = _ask(question="Linux ?", podcast="Show A")

    assert "## Sources (3 résultats)" in answer
    assert "[Show B]" not in answer


def test_episode_filter_does_not_leak_the_same_number_of_another_podcast() -> None:
    answer = _ask(question="Linux ?", podcast="Show A", episode_number=1)

    assert "## Sources (1 résultats)" in answer
    assert "[Show B]" not in answer


def test_episode_number_without_podcast_is_refused() -> None:
    with pytest.raises(ValueError, match="episode_number needs a podcast"):
        _ask(question="Linux ?", episode_number=1)


def test_blank_podcast_counts_as_no_podcast() -> None:
    assert "## Sources (5 résultats)" in _ask(question="Linux ?", podcast="   ")


def test_reranker_decides_how_many_chunks_come_back() -> None:
    answer = _ask(RecordingReranker(top_n=2), question="Linux ?")

    assert "## Sources (2 résultats)" in answer


def test_reranker_is_not_called_when_nothing_is_retrieved() -> None:
    reranker = RecordingReranker()

    answer = _ask(reranker, question="Linux ?", podcast="Unknown show")

    assert answer == "Aucun résultat trouvé."
    assert reranker.questions == []


def test_context_is_sent_to_the_reranker_with_the_question() -> None:
    reranker = RecordingReranker()

    _ask(reranker, question="Et Linux ?", context="On parlait de Windows")

    assert reranker.questions == [
        "Context: On parlait de Windows\n\nQuestion: Et Linux ?"
    ]


def test_question_about_recent_episodes_lists_newest_first() -> None:
    answer = _ask(question="Les derniers épisodes ?", podcast="Show A")

    assert (
        answer.index("Épisode 3")
        < answer.index("Épisode 2")
        < answer.index("Épisode 1")
    )


def test_status_reports_the_configuration() -> None:
    async def run() -> dict:
        service = PodcastQueryService(
            _config(collection_name=COLLECTION),
            index=await _build_index(),
            reranker=RecordingReranker(),
        )
        return service.get_status()

    status = asyncio.run(run())

    assert status["service_type"] == "stateless"
    assert status["collection_name"] == COLLECTION
    assert status["similarity_top_k"] == 10
    assert status["rerank_top_n"] == 5


def test_service_building_its_own_index_needs_a_voyage_key() -> None:
    with pytest.raises(ValueError, match="VOYAGE_API_KEY is required"):
        PodcastQueryService(_config(), reranker=RecordingReranker())


def test_service_building_its_own_reranker_needs_a_cohere_key() -> None:
    async def run() -> None:
        PodcastQueryService(_config(), index=await _build_index())

    with pytest.raises(ValueError, match="COHERE_API_KEY is required"):
        asyncio.run(run())
