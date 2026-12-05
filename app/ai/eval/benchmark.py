"""
CLI Benchmark for NetDocVault AI RAG Pipeline.
Measures embedding latency, hybrid search latency, LLM generation latency, and peak memory
in both mock (CI verification) and live (Ollama/Qdrant VMware calibration) modes.

Usage:
    python -m app.ai.eval.benchmark --mode mock --runs 5
    python -m app.ai.eval.benchmark --mode live --runs 5
"""
import argparse
import os
import statistics
import tempfile
import time
import tracemalloc
from typing import Dict, Any

import httpx

from app import create_app
from config import Config
from models import db, User, Category
from seed import seed_initial_data
from app.ai.providers import get_embedding_provider, get_llm_provider, get_reranker_provider
from app.ai.retrieval.qdrant_store import QdrantStore
from app.ai.retrieval.hybrid import retrieve_hybrid_chunks
from app.ai.security import get_ai_accessible_document_ids, get_user_clearance
from app.ai.generation.pipeline import run_rag_query
from app.ai.eval.runner import (
    _EvalInMemoryQdrantBackend,
    _GroundedMockLLM,
    _make_eval_hash_embedder,
    _seed_eval_corpus,
)


def run_benchmark(mode: str = 'mock', runs: int = 5) -> Dict[str, Any]:
    """Run ingestion + retrieval + E2E RAG latency & memory benchmark."""
    tracemalloc.start()
    with tempfile.TemporaryDirectory(prefix='netdocvault_bench_') as tmp_dir:
        db_file = os.path.join(tmp_dir, 'bench.db')
        storage_dir = os.path.join(tmp_dir, 'storage')
        os.makedirs(storage_dir, exist_ok=True)

        class BenchConfig(Config):
            TESTING = True
            RATELIMIT_ENABLED = False
            SQLALCHEMY_DATABASE_URI = f'sqlite:///{db_file}'
            UPLOAD_FOLDER = storage_dir
            AI_ENABLED = True
            AI_RERANKER_ENABLED = False
            QDRANT_COLLECTION = f'netdocvault_bench_{int(time.time())}'

        app = create_app(BenchConfig)

        if mode == 'mock':
            backend = _EvalInMemoryQdrantBackend()
            embedder = _make_eval_hash_embedder()
            qdrant_store = QdrantStore(
                url='http://qdrant:6333',
                collection_name=BenchConfig.QDRANT_COLLECTION,
                transport=httpx.MockTransport(backend.handler),
            )
            llm = _GroundedMockLLM()
            reranker = get_reranker_provider()
        elif mode == 'live':
            embedder = get_embedding_provider()
            qdrant_store = QdrantStore(
                url=BenchConfig.QDRANT_URL,
                collection_name=BenchConfig.QDRANT_COLLECTION,
            )
            llm = get_llm_provider()
            reranker = get_reranker_provider()
        else:
            raise ValueError(f'Unsupported benchmark mode: {mode}')

        embed_ms_list = []
        retrieval_ms_list = []
        e2e_ms_list = []

        sample_questions = [
            'Berapa IP gateway utama dan VLAN manajemen pada pendahuluan infrastruktur?',
            'Apa nomor Area OSPF dan nama antarmuka yang harus dipastikan up/up saat failover?',
            'Apa subnet dan gateway untuk Zona Lab A pada SOP pemeliharaan switch?',
            'Apa nama VLAN dan subnet untuk VLAN_ID 204 DATA_TERMINAL_DUMMY?',
            'Berapa IP address dan allowed VLAN pada interface GigabitEthernet1/0/24?',
        ]

        try:
            with app.app_context():
                db.create_all()
                seed_initial_data()
                admin_user = User.query.filter_by(role='admin').first()

                t_ingest0 = time.monotonic()
                _seed_eval_corpus(app, admin_user, embedder, qdrant_store)
                ingest_ms = int((time.monotonic() - t_ingest0) * 1000)

                allowed_ids = get_ai_accessible_document_ids(admin_user)
                clearance = get_user_clearance(admin_user)

                for i in range(max(1, runs)):
                    q = sample_questions[i % len(sample_questions)]

                    t_e0 = time.monotonic()
                    embedder.embed(q)
                    embed_ms_list.append(int((time.monotonic() - t_e0) * 1000))

                    t_r0 = time.monotonic()
                    retrieve_hybrid_chunks(
                        query=q,
                        allowed_doc_ids=allowed_ids,
                        user_clearance=clearance,
                        embedding_provider=embedder,
                        qdrant_store=qdrant_store,
                        reranker_provider=reranker,
                    )
                    retrieval_ms_list.append(int((time.monotonic() - t_r0) * 1000))

                    t_q0 = time.monotonic()
                    run_rag_query(
                        user=admin_user,
                        question=q,
                        fallback_lang='id',
                        llm_provider=llm,
                        embedding_provider=embedder,
                        qdrant_store=qdrant_store,
                        reranker_provider=reranker,
                    )
                    e2e_ms_list.append(int((time.monotonic() - t_q0) * 1000))
        finally:
            with app.app_context():
                db.session.remove()
                db.engine.dispose()

    current_mem, peak_mem = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    return {
        'mode': mode,
        'runs': max(1, runs),
        'corpus_ingest_ms': ingest_ms,
        'embed_avg_ms': round(statistics.mean(embed_ms_list), 2),
        'retrieval_avg_ms': round(statistics.mean(retrieval_ms_list), 2),
        'e2e_avg_ms': round(statistics.mean(e2e_ms_list), 2),
        'e2e_max_ms': max(e2e_ms_list),
        'python_peak_tracemalloc_mb': round(peak_mem / (1024 * 1024), 2),
    }


def main():
    parser = argparse.ArgumentParser(description='NetDocVault AI Benchmark Runner')
    parser.add_argument('--mode', choices=['mock', 'live'], default='mock')
    parser.add_argument('--runs', type=int, default=5)
    args = parser.parse_args()

    res = run_benchmark(mode=args.mode, runs=args.runs)
    print('=== NetDocVault AI Benchmark Result ===')
    for k, v in res.items():
        print(f'{k}: {v}')


if __name__ == '__main__':
    main()
