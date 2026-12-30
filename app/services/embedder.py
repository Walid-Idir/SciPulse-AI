"""Service d'embeddings (`sentence-transformers`) et base vectorielle persistante (`ChromaDB`)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Optional

import chromadb
from chromadb.api import ClientAPI

from app.models.schemas import Article, ArticleSummary

logger = logging.getLogger(__name__)

EmbeddingFn = Callable[[list[str]], list[list[float]]]


class EmbedderService:
    """Calcule les embeddings des résumés structurés et les indexe dans ChromaDB."""

    COLLECTION_NAME = "scientific_summaries"

    def __init__(
        self,
        *,
        persist_dir: str = "./data/chroma",
        model_name: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        chroma_client: Optional[ClientAPI] = None,
        embedding_fn: Optional[EmbeddingFn] = None,
    ) -> None:
        self.persist_dir = persist_dir
        self.model_name = model_name
        self._custom_embedding_fn = embedding_fn
        self._st_model: Any = None

        if chroma_client is not None:
            self._client = chroma_client
        else:
            Path(persist_dir).mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(path=persist_dir)

        self._collection = self._client.get_or_create_collection(
            name=self.COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )

    def _get_model(self) -> Any:
        """Charge paresseusement le modèle `SentenceTransformer` au premier appel."""
        if self._st_model is None:
            from sentence_transformers import SentenceTransformer

            logger.info("Chargement du modèle d'embeddings '%s'...", self.model_name)
            self._st_model = SentenceTransformer(self.model_name)
        return self._st_model

    def encode_texts(self, texts: list[str]) -> list[list[float]]:
        """Encode une liste de textes en vecteurs flottants."""
        if not texts:
            return []
        if self._custom_embedding_fn is not None:
            return self._custom_embedding_fn(texts)
        model = self._get_model()
        vectors = model.encode(texts, normalize_embeddings=True)
        return [vec.tolist() for vec in vectors]

    @staticmethod
    def _build_document_text(article: Article, summary: Optional[ArticleSummary]) -> str:
        """Construit le texte à vectoriser (résumé structuré prioritaire, sinon titre + abstract)."""
        if summary is not None:
            return f"Titre : {article.titre}\n{summary.to_embedding_text()}"
        return f"Titre : {article.titre}\nAbstract : {article.abstract}"

    def index_articles(
        self,
        articles: list[Article],
        summaries_by_id: dict[str, ArticleSummary],
    ) -> int:
        """Indexe (upsert) les résumés des articles dans ChromaDB.

        Retourne le nombre de vecteurs indexés lors de cet appel.
        """
        if not articles:
            return 0

        ids: list[str] = []
        documents: list[str] = []
        metadatas: list[dict[str, Any]] = []

        for article in articles:
            ids.append(article.id)
            documents.append(
                self._build_document_text(article, summaries_by_id.get(article.id))
            )
            metadatas.append(
                {
                    "article_id": article.id,
                    "titre": article.titre[:300],
                    "annee": int(article.annee),
                    "source": article.source,
                }
            )

        embeddings = self.encode_texts(documents)
        self._collection.upsert(
            ids=ids,
            documents=documents,
            embeddings=embeddings,
            metadatas=metadatas,
        )
        return len(ids)

    def get_embeddings(
        self, article_ids: Optional[list[str]] = None
    ) -> tuple[list[str], list[list[float]], list[dict[str, Any]]]:
        """Récupère les vecteurs et métadonnées stockés dans ChromaDB."""
        kwargs: dict[str, Any] = {"include": ["embeddings", "metadatas"]}
        if article_ids is not None:
            if not article_ids:
                return [], [], []
            kwargs["ids"] = article_ids

        raw = self._collection.get(**kwargs)
        ids = list(raw.get("ids") or [])
        raw_embeddings = raw.get("embeddings")
        embeddings: list[list[float]] = (
            [list(map(float, vec)) for vec in raw_embeddings]
            if raw_embeddings is not None
            else []
        )
        metadatas = list(raw.get("metadatas") or [])
        return ids, embeddings, metadatas

    def search_similar(
        self,
        query_text: str,
        *,
        n_results: int = 5,
    ) -> list[dict[str, Any]]:
        """Recherche sémantique dans ChromaDB (prépare également le RAG de Phase 4)."""
        total = self.count()
        if total == 0 or not query_text.strip():
            return []

        query_embedding = self.encode_texts([query_text])[0]
        k = min(max(1, n_results), total)
        raw = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=k,
            include=["documents", "metadatas", "distances"],
        )

        ids = (raw.get("ids") or [[]])[0]
        docs = (raw.get("documents") or [[]])[0]
        metas = (raw.get("metadatas") or [[]])[0]
        dists = (raw.get("distances") or [[]])[0]

        results: list[dict[str, Any]] = []
        for idx, art_id in enumerate(ids):
            distance = float(dists[idx]) if idx < len(dists) else 1.0
            results.append(
                {
                    "article_id": art_id,
                    "document": docs[idx] if idx < len(docs) else "",
                    "metadata": metas[idx] if idx < len(metas) else {},
                    "distance": distance,
                    "score": round(max(0.0, 1.0 - distance), 4),
                }
            )
        return results

    def count(self) -> int:
        """Retourne le nombre total de vecteurs stockés dans ChromaDB."""
        return int(self._collection.count())

    def clear(self) -> None:
        """Vide complètement la collection ChromaDB."""
        self._client.delete_collection(name=self.COLLECTION_NAME)
        self._collection = self._client.get_or_create_collection(
            name=self.COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
