import os, uuid
from functools import lru_cache
from qdrant_client import QdrantClient, models
from sentence_transformers import SentenceTransformer
@lru_cache
def encoder(): return SentenceTransformer(os.getenv('EMBED_MODEL','sentence-transformers/all-MiniLM-L6-v2'))
def client(): return QdrantClient(url=os.getenv('QDRANT_URL','http://qdrant:6333'))
def delete_points(collection, field, value):
    c=client()
    if c.collection_exists(collection):
        c.delete(
            collection_name=collection,
            points_selector=models.FilterSelector(
                filter=models.Filter(must=[models.FieldCondition(key=field,match=models.MatchValue(value=value))])
            ),
            wait=True,
        )
def index(collection, source, body, metadata):
    c=client(); e=encoder()
    if not c.collection_exists(collection):
        try: c.create_collection(collection,vectors_config=models.VectorParams(size=e.get_sentence_embedding_dimension(),distance=models.Distance.COSINE))
        except Exception:
            if not c.collection_exists(collection): raise
    body=body.strip()
    chunks=[body[i:i+1200] for i in range(0,len(body),1000)]
    if not chunks: raise ValueError('No extractable text')
    vectors=e.encode(chunks,normalize_embeddings=True).tolist()
    c.upsert(collection,points=[models.PointStruct(id=str(uuid.uuid5(uuid.NAMESPACE_URL,f'{source}:{i}')),vector=v,payload={**metadata,'ref':f'{source}:{i}','text':t,'source':source}) for i,(t,v) in enumerate(zip(chunks,vectors))])
def retrieve(collection, question, field, values, limit=8):
    if not values:return []
    c=client()
    if not c.collection_exists(collection):return []
    filt=models.Filter(must=[models.FieldCondition(key=field,match=models.MatchAny(any=values))])
    return [p.payload for p in c.query_points(collection,query=encoder().encode(question,normalize_embeddings=True).tolist(),query_filter=filt,limit=limit).points]
