"""
=============================================================================
scripts/build_embeddings.py - Precompute Neural Embeddings for Active Jobs
=============================================================================

Generates 384-dimensional normalized semantic vectors for all active jobs in
data/processed/jobs.db using sentence-transformers/all-MiniLM-L6-v2 via FastEmbed
(ONNX Runtime) and stores them in data/processed/job_embeddings.npz for
sub-50ms production retrieval.
=============================================================================
"""

import os
import sys
import time
import numpy as np

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from fastembed import TextEmbedding
from src.database import JobsDatabase
from config import DB_PATH


def main():
    t0 = time.time()
    db = JobsDatabase(DB_PATH)
    jobs = db.get_jobs_for_matching()
    if not jobs:
        print("No jobs found in database.")
        return

    print(f"Loaded {len(jobs)} active jobs from {DB_PATH}")
    job_ids = []
    texts = []
    for j in jobs:
        jid = str(j.get("job_id") or j.get("id"))
        title = j.get("title") or ""
        skills = " ".join(str(s) for s in (j.get("required_skills") or []))
        desc = (j.get("cleaned_description") or j.get("description") or "")[:700]
        job_ids.append(jid)
        texts.append(f"{title}. Skills: {skills}. {desc}".strip())

    print("Initializing sentence-transformers/all-MiniLM-L6-v2 (ONNX FastEmbed)...")
    model = TextEmbedding(model_name="sentence-transformers/all-MiniLM-L6-v2")

    print("Generating normalized 384-d neural embeddings...")
    embeddings_list = list(model.embed(texts, batch_size=64))
    emb_matrix = np.asarray(embeddings_list, dtype=np.float32)

    # L2 normalize for instant dot-product cosine similarity
    norms = np.linalg.norm(emb_matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    emb_matrix = emb_matrix / norms

    out_path = os.path.join(PROJECT_ROOT, "data", "processed", "job_embeddings.npz")
    np.savez_compressed(
        out_path,
        job_ids=np.array(job_ids),
        embeddings=emb_matrix,
        model_name=np.array(["sentence-transformers/all-MiniLM-L6-v2"])
    )

    elapsed = round(time.time() - t0, 2)
    size_mb = round(os.path.getsize(out_path) / (1024 * 1024), 2)
    print(f"Saved {emb_matrix.shape} embeddings to {out_path} ({size_mb} MB) in {elapsed}s")


if __name__ == "__main__":
    main()
