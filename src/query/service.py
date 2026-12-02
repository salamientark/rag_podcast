"""
Core podcast query service - stateless RAG processing.

This module provides the PodcastQueryService class that handles:
- VoyageAI embeddings with existing Qdrant vectors
- LlamaIndex retrieval with Cohere reranking
- Stateless single-shot queries (no conversation memory)
- Returns raw chunks for MCP client synthesis
"""

import logging
from typing import List, Optional

from llama_index.core import Settings, VectorStoreIndex
from llama_index.core.postprocessor.types import BaseNodePostprocessor
from llama_index.core.retrievers import VectorIndexRetriever
from llama_index.core.schema import NodeWithScore
from llama_index.core.vector_stores.types import MetadataFilter, MetadataFilters
from llama_index.embeddings.voyageai import VoyageEmbedding
from llama_index.vector_stores.qdrant import QdrantVectorStore
from qdrant_client import AsyncQdrantClient, QdrantClient

from .config import QueryConfig
from .postprocessors import get_cohere_reranker, sort_nodes_temporally


class PodcastQueryService:
    """
    Core stateless RAG service for podcast content.

    Handles vector retrieval with Cohere reranking, returning raw chunks
    for the MCP client to synthesize. No LLM generation at this layer.
    """

    def __init__(
        self,
        config: QueryConfig,
        *,
        index: Optional[VectorStoreIndex] = None,
        reranker: Optional[BaseNodePostprocessor] = None,
    ):
        """
        Initialize the core query service.

        Args:
            config: QueryConfig instance with all settings
            index: Index to search. When omitted, the service connects to the
                Qdrant collection named in `config` and embeds with VoyageAI.
            reranker: Postprocessor that reorders retrieved chunks. When
                omitted, the Cohere reranker named in `config` is used.

        Raises:
            ConnectionError: If unable to connect to Qdrant
            ValueError: If an API key needed by a part that was not passed in
                is missing
        """
        self.config = config
        self.logger = logging.getLogger(__name__)

        try:
            self._validate_config(
                needs_voyage=index is None, needs_cohere=reranker is None
            )
            if index is None:
                self._setup_models()
                self._setup_vector_store()
            else:
                self.index = index
            self._setup_query_engine(reranker)
            self.logger.info("Podcast query service initialized successfully")
        except Exception as e:
            self.logger.error(f"Failed to initialize query service: {e}")
            raise

    def _validate_config(self, needs_voyage: bool = True, needs_cohere: bool = True):
        """Validate the API keys of the parts the service builds itself.

        Args:
            needs_voyage: Whether the service builds its own index.
            needs_cohere: Whether the service builds its own reranker.

        Raises:
            ValueError: If a required API key is missing.
        """
        if needs_voyage and not self.config.voyage_api_key:
            raise ValueError("VOYAGE_API_KEY is required")

        if needs_cohere and not self.config.cohere_api_key:
            raise ValueError("COHERE_API_KEY is required")

    def _setup_models(self):
        """Configure embedding model.

        Sets global LlamaIndex `Settings` for the embed model.

        Raises:
            Exception: If model initialization fails.
        """
        # VoyageAI embeddings (compatible with existing vectors)
        Settings.embed_model = VoyageEmbedding(
            voyage_api_key=self.config.voyage_api_key,
            model_name=self.config.embedding_model,
            output_dimension=self.config.embedding_dimensions,
        )

        self.logger.info(f"Embedding model configured: {self.config.embedding_model}")

    def _setup_vector_store(self):
        """Initialize the Qdrant vector store and LlamaIndex index.

        Connects to Qdrant, validates the configured collection exists, and builds
        a `VectorStoreIndex` backed by the existing vectors.

        Raises:
            ConnectionError: If Qdrant is unreachable or the collection is missing.
        """
        try:
            # Use sync client for initial connection test
            sync_client = QdrantClient(
                url=self.config.qdrant_url, api_key=self.config.qdrant_api_key
            )

            # Test connection by checking if collection exists
            collections = sync_client.get_collections()
            collection_names = [col.name for col in collections.collections]

            if self.config.collection_name not in collection_names:
                raise ConnectionError(
                    f"Collection '{self.config.collection_name}' not found. "
                    f"Available: {collection_names}"
                )

            # Create async client for vector store
            async_client = AsyncQdrantClient(
                url=self.config.qdrant_url, api_key=self.config.qdrant_api_key
            )

            # Create vector store with both sync and async clients
            self.vector_store = QdrantVectorStore(
                client=sync_client,  # Sync client for query operations
                aclient=async_client,  # Async client for async operations
                collection_name=self.config.collection_name,
            )

            # Create index from existing vectors
            self.index = VectorStoreIndex.from_vector_store(self.vector_store)

            self.logger.info(
                f"Connected to Qdrant collection: {self.config.collection_name}"
            )

        except Exception as e:
            self.logger.error(f"Failed to connect to Qdrant: {e}")
            raise ConnectionError(
                f"Cannot connect to Qdrant at {self.config.qdrant_url}: {e}"
            )

    def _setup_query_engine(self, reranker: Optional[BaseNodePostprocessor] = None):
        """Configure the retriever and the reranker.

        Args:
            reranker: Reranker to use instead of building the Cohere one.
        """
        # Create retriever (fetches more candidates for reranking)
        self.retriever = VectorIndexRetriever(
            index=self.index,
            similarity_top_k=self.config.similarity_top_k,
        )

        # `_validate_config` has checked the Cohere key when it is needed.
        self.reranker = reranker or get_cohere_reranker(
            api_key=str(self.config.cohere_api_key),
            model=self.config.cohere_rerank_model,
            top_n=self.config.rerank_top_n,
        )

        self.logger.info(
            f"Query engine configured: top_k={self.config.similarity_top_k}, "
            f"rerank_top_n={self.config.rerank_top_n}, "
            f"rerank_model={self.config.cohere_rerank_model}"
        )

    async def _retrieve_nodes(
        self,
        retriever,
        enhanced_question: str,
    ) -> List[NodeWithScore]:
        """Retrieve candidate nodes for a question.

        Args:
            retriever: LlamaIndex retriever to use (optionally filtered).
            enhanced_question: Question string (possibly augmented with context).

        Returns:
            List of retrieved nodes with scores.
        """
        return await retriever.aretrieve(enhanced_question)

    def _format_chunks_as_markdown(self, nodes: List[NodeWithScore]) -> str:
        """Format retrieved chunks as markdown for MCP client consumption.

        Args:
            nodes: List of reranked nodes with scores

        Returns:
            Markdown-formatted string with episode metadata and chunk content
        """
        if not nodes:
            return "Aucun résultat trouvé."

        parts = [f"## Sources ({len(nodes)} résultats)\n"]

        for node in nodes:
            metadata = getattr(node.node, "metadata", {}) or {}
            episode_id = metadata.get("episode_id", "?")
            title = metadata.get("title", "Épisode inconnu")
            pub_date = metadata.get("publication_date", "")
            podcast = metadata.get("podcast", "")
            score = node.score if node.score is not None else 0.0

            # Get chunk text
            try:
                text = node.node.get_content()
            except Exception:
                text = "[Contenu non disponible]"

            # Format header
            header = f"### Épisode {episode_id}: {title}"
            if podcast:
                header = f"### [{podcast}] Épisode {episode_id}: {title}"

            # Format metadata line
            meta_parts = []
            if pub_date:
                meta_parts.append(f"**Date:** {pub_date}")
            meta_parts.append(f"**Score:** {score:.2f}")
            meta_line = " | ".join(meta_parts)

            parts.append(f"{header}\n{meta_line}\n\n{text}\n\n---\n")

        return "\n".join(parts)

    async def query(
        self,
        question: str,
        context: Optional[str] = None,
        *,
        podcast: Optional[str] = None,
        episode_number: Optional[int] = None,
    ) -> str:
        """
        Process a single query and return formatted chunks.

        Uses vector retrieval + Cohere reranking, then formats the top chunks
        as markdown for the MCP client to synthesize.

        Args:
            question: User's question in French
            context: Optional context from external conversation management
            podcast: Optional podcast name to filter retrieval (exact match on Qdrant payload `podcast`). If omitted, searches across all podcasts.
            episode_number: Optional episode number to restrict retrieval to one episode (Qdrant payload `episode_id`). Only meaningful with `podcast`, since numbers restart in each podcast.

        Returns:
            Markdown-formatted chunks with episode metadata

        Raises:
            ValueError: If `episode_number` is given without `podcast`.
            Exception: If query processing fails
        """
        normalized_podcast = (podcast or "").strip() or None
        if episode_number is not None and normalized_podcast is None:
            raise ValueError(
                "episode_number needs a podcast: numbers restart in each podcast"
            )
        retriever = self.retriever

        try:
            self.logger.debug(f"Processing query: {question[:50]}...")

            # If context is provided, combine it with the question
            if context:
                enhanced_question = f"Context: {context}\n\nQuestion: {question}"
            else:
                enhanced_question = question

            if normalized_podcast:
                self.logger.debug(f"Applying podcast filter: {normalized_podcast}")
                filters = [MetadataFilter(key="podcast", value=normalized_podcast)]
                if episode_number is not None:
                    filters.append(
                        MetadataFilter(key="episode_id", value=episode_number)
                    )
                retriever_filters = MetadataFilters(filters=filters)
                retriever = VectorIndexRetriever(
                    index=self.index,
                    similarity_top_k=self.config.similarity_top_k,
                    filters=retriever_filters,
                )

            # Retrieve nodes
            retrieved_nodes = await self._retrieve_nodes(
                retriever,
                enhanced_question,
            )

            # Early return if no nodes retrieved (avoid unnecessary reranker API call)
            if not retrieved_nodes:
                return self._format_chunks_as_markdown([])

            # Apply Cohere reranking first (semantic relevance)
            reranked_nodes = self.reranker.postprocess_nodes(
                retrieved_nodes, query_str=enhanced_question
            )

            # Then apply temporal sorting if needed (for "derniers épisodes" queries)
            sorted_nodes = sort_nodes_temporally(reranked_nodes, enhanced_question)

            self.logger.debug(
                f"Retrieved {len(retrieved_nodes)} → reranked to {len(reranked_nodes)} → sorted {len(sorted_nodes)}"
            )

            # Format as markdown for MCP client
            return self._format_chunks_as_markdown(sorted_nodes)

        except Exception as e:
            self.logger.error(f"Query processing failed: {e}")
            raise

    def get_status(self) -> dict:
        """
        Get service status and configuration info.

        Returns:
            Dictionary with service status information
        """
        return {
            "service_type": "stateless",
            "collection_name": self.config.collection_name,
            "qdrant_url": self.config.qdrant_url,
            "embedding_model": self.config.embedding_model,
            "reranking_enabled": True,
            "rerank_model": self.config.cohere_rerank_model,
            "similarity_top_k": self.config.similarity_top_k,
            "rerank_top_n": self.config.rerank_top_n,
        }
