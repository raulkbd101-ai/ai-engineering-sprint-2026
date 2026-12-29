import uuid
from pathlib import Path
from google import genai
from google.genai import types
from qdrant_client import QdrantClient, models

COLLECTION_NAME = "incident_runbooks"
DENSE_VECTOR_NAME = "dense"
SPARSE_VECTOR_NAME = "bm25"
EMBED_MODEL = "gemini-embedding-001"
EMBED_DIM = 768


def get_qdrant_client(url: str = "http://localhost:6333") -> QdrantClient:
    return QdrantClient(url=url)


def embed_texts(texts: list[str], api_key: str, task_type: str) -> list[list[float]]:
    client = genai.Client(api_key=api_key)
    result = client.models.embed_content(
        model=EMBED_MODEL,
        contents=texts,
        config=types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=EMBED_DIM,
        ),
    )
    return [emb.values for emb in result.embeddings]


def ensure_collection(client: QdrantClient, collection_name: str = COLLECTION_NAME) -> None:
    if client.collection_exists(collection_name):
        return
    client.create_collection(
        collection_name=collection_name,
        vectors_config={
            DENSE_VECTOR_NAME: models.VectorParams(
                size=EMBED_DIM,
                distance=models.Distance.COSINE,
            )
        },
        sparse_vectors_config={
            SPARSE_VECTOR_NAME: models.SparseVectorParams(
                modifier=models.Modifier.IDF,
            )
        },
    )


def ingest_runbooks(
    runbooks_dir: Path,
    api_key: str,
    qdrant_url: str = "http://localhost:6333",
    collection_name: str = COLLECTION_NAME,
) -> int:
    client = get_qdrant_client(qdrant_url)
    ensure_collection(client, collection_name)

    files = sorted(runbooks_dir.glob("*.md"))
    if not files:
        return 0

    texts = [f.read_text(encoding="utf-8") for f in files]
    dense_vectors = embed_texts(texts, api_key=api_key, task_type="RETRIEVAL_DOCUMENT")

    points: list[models.PointStruct] = []
    for path, text, vector in zip(files, texts, dense_vectors):
        env = "staging" if "legacy" in path.stem else "prod"
        source_system = "looker" if "looker" in path.stem else "tableau-server"
        points.append(
            models.PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_DNS, path.name)),
                vector={
                    DENSE_VECTOR_NAME: vector,
                    SPARSE_VECTOR_NAME: models.Document(text=text, model="Qdrant/bm25"),
                },
                payload={
                    "source_file": path.name,
                    "source_system": source_system,
                    "env": env,
                    "text": text,
                },
            )
        )

    client.upsert(collection_name=collection_name, points=points)
    return len(points)


def retrieve_hybrid_runbooks(
    query: str,
    api_key: str,
    source_system: str,
    env: str = "prod",
    limit: int = 3,
    qdrant_url: str = "http://localhost:6333",
    collection_name: str = COLLECTION_NAME,
) -> list[dict]:
    client = get_qdrant_client(qdrant_url)
    query_vector = embed_texts([query], api_key=api_key, task_type="RETRIEVAL_QUERY")[0]

    rbac_filter = models.Filter(
        must=[
            models.FieldCondition(key="env", match=models.MatchValue(value=env)),
            models.FieldCondition(key="source_system", match=models.MatchValue(value=source_system)),
        ]
    )

    response = client.query_points(
        collection_name=collection_name,
        prefetch=[
            models.Prefetch(
                query=query_vector,
                using=DENSE_VECTOR_NAME,
                filter=rbac_filter,
                limit=limit * 3,
            ),
            models.Prefetch(
                query=models.Document(text=query, model="Qdrant/bm25"),
                using=SPARSE_VECTOR_NAME,
                filter=rbac_filter,
                limit=limit * 3,
            ),
        ],
        query=models.FusionQuery(fusion=models.Fusion.RRF),
        limit=limit,
        with_payload=True,
    )

    return [
        {
            "source_file": pt.payload.get("source_file", ""),
            "env": pt.payload.get("env", ""),
            "score": pt.score,
            "text": pt.payload.get("text", ""),
        }
        for pt in response.points
    ]