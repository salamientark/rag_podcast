"""Tests for the ordering of retrieved chunks."""

import pytest
from llama_index.core.schema import NodeWithScore, TextNode

from src.query.postprocessors import sort_nodes_temporally


def _node(episode_id: int, score: float) -> NodeWithScore:
    return NodeWithScore(
        node=TextNode(
            text=f"episode {episode_id}", metadata={"episode_id": episode_id}
        ),
        score=score,
    )


def _episode_ids(nodes: list[NodeWithScore]) -> list[int]:
    return [node.node.metadata["episode_id"] for node in nodes]


@pytest.fixture
def by_relevance() -> list[NodeWithScore]:
    return [_node(5, 0.9), _node(12, 0.8), _node(3, 0.7)]


def test_plain_question_keeps_relevance_order(
    by_relevance: list[NodeWithScore],
) -> None:
    sorted_nodes = sort_nodes_temporally(by_relevance, "Que pensent-ils de Linux ?")

    assert _episode_ids(sorted_nodes) == [5, 12, 3]


@pytest.mark.parametrize(
    "question",
    [
        "Quels sont les derniers épisodes ?",
        "Le DERNIER épisode parle de quoi ?",
        "Quoi de récent ?",
        "Les nouvelles de la semaine",
    ],
)
def test_question_about_recent_episodes_puts_newest_first(
    by_relevance: list[NodeWithScore], question: str
) -> None:
    assert _episode_ids(sort_nodes_temporally(by_relevance, question)) == [12, 5, 3]


def test_sorting_does_not_change_the_input_list(
    by_relevance: list[NodeWithScore],
) -> None:
    sort_nodes_temporally(by_relevance, "derniers épisodes")

    assert _episode_ids(by_relevance) == [5, 12, 3]


def test_no_nodes_gives_no_nodes() -> None:
    assert sort_nodes_temporally([], "derniers épisodes") == []
