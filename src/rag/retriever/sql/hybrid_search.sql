-- Hybrid BM25 (pg_search) + semantic (pgvector) search fused via Reciprocal Rank Fusion.
-- Weights: BM25 0.6, semantic 0.4, k=60. Bind params: :sid, :q, :emb, :fetch, :top_k.
WITH bm25 AS (
  SELECT id, doc_id, csv_path, description, keywords,
         row_number() OVER (ORDER BY paradedb.score(id) DESC) AS r
  FROM csv_catalog
  WHERE session_id = :sid AND id @@@ paradedb.match('doc_text', :q)
  LIMIT :fetch
),
sem AS (
  SELECT id, doc_id, csv_path, description, keywords,
         row_number() OVER (ORDER BY embedding <=> CAST(:emb AS vector)) AS r
  FROM csv_catalog
  WHERE session_id = :sid
  LIMIT :fetch
)
SELECT COALESCE(bm25.doc_id, sem.doc_id) AS doc_id,
       COALESCE(bm25.csv_path, sem.csv_path) AS csv_path,
       COALESCE(bm25.description, sem.description) AS description,
       COALESCE(bm25.keywords, sem.keywords) AS keywords,
       (COALESCE(0.6/(60 + bm25.r), 0) + COALESCE(0.4/(60 + sem.r), 0)) AS score
FROM bm25 FULL OUTER JOIN sem USING (id)
ORDER BY score DESC
LIMIT :top_k
