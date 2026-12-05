"""
Phase 5 Evaluation, Benchmark, Backup Script, and Documentation Verification Tests.
"""
import os
from app.ai.eval.runner import (
    DEFAULT_DATASET_PATH,
    load_golden_dataset,
    run_golden_evaluation,
)
from app.ai.eval.benchmark import run_benchmark


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


def test_golden_eval_dataset_size_and_targets(tmp_path):
    """Golden dataset has >= 40 items and passes accuracy & zero-leak targets in mock mode."""
    dataset = load_golden_dataset(DEFAULT_DATASET_PATH)
    assert len(dataset) >= 40

    categories = {item['category'] for item in dataset}
    assert {'in_domain_pdf', 'in_domain_docx', 'in_domain_xlsx', 'in_domain_cfg', 'in_domain_vsdx', 'out_of_domain', 'security_rbac'}.issubset(categories)

    report_file = tmp_path / 'EVALUATION.md'
    summary = run_golden_evaluation(mode='mock', report_path=str(report_file))

    assert summary['total_questions'] == len(dataset)
    assert summary['document_accuracy_pct'] >= 98.0
    assert summary['location_accuracy_pct'] >= 95.0
    assert summary['ood_refusal_accuracy_pct'] >= 95.0
    assert summary['rbac_leak_count'] == 0
    assert summary['passed_targets'] is True

    text = report_file.read_text(encoding='utf-8')
    assert 'Akurasi Dokumen Sitasi' in text
    assert 'Kebocoran RBAC & Rahasia' in text
    assert 'LULUS TARGET' in text


def test_benchmark_runner_mock_metrics():
    """Benchmark CLI helper returns valid latency & traced memory stats."""
    res = run_benchmark(mode='mock', runs=2)
    assert res['mode'] == 'mock'
    assert res['runs'] == 2
    assert res['corpus_ingest_ms'] >= 0
    assert res['retrieval_avg_ms'] >= 0
    assert res['e2e_avg_ms'] >= 0
    assert res['python_peak_tracemalloc_mb'] > 0


def test_backup_scripts_and_ops_docs_present():
    """Verify backup scripts include WAL/Qdrant snapshot logic and RUNBOOK/glossary exist."""
    ps1 = os.path.join(PROJECT_ROOT, 'backup.ps1')
    sh = os.path.join(PROJECT_ROOT, 'backup.sh')
    runbook = os.path.join(PROJECT_ROOT, 'docs', 'ai-assistant', 'RUNBOOK.md')
    eval_md = os.path.join(PROJECT_ROOT, 'docs', 'ai-assistant', 'EVALUATION.md')
    glossary = os.path.join(PROJECT_ROOT, 'docs', 'i18n-glossary.md')

    for p in (ps1, sh, runbook, eval_md, glossary):
        assert os.path.exists(p), f'Missing deliverable: {p}'

    ps1_txt = open(ps1, encoding='utf-8').read()
    sh_txt = open(sh, encoding='utf-8').read()
    assert '/snapshots' in ps1_txt
    assert 'sqlite3.connect' in ps1_txt
    assert '/snapshots' in sh_txt
    assert '.backup' in sh_txt

    runbook_txt = open(runbook, encoding='utf-8').read()
    assert 'ollama_models' in runbook_txt
    assert 'PostgreSQL' in runbook_txt
    assert 'docker-compose.gpu.yml' in runbook_txt

    glossary_txt = open(glossary, encoding='utf-8').read()
    assert 'Asisten AI Dokumen (RAG)' in glossary_txt
