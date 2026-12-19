"""Evaluation harness: retrieval quality, chunking comparison, and an access-control red team.

Run from the backend/ folder with the venv active (Qdrant must be running):

    python evals\\run_evals.py                 # fast: no LLM calls
    python evals\\run_evals.py --with-llm      # + classifier and end-to-end agent checks

What it does (and does NOT do):
  * Builds THROW-AWAY Qdrant collections named eval_tmp_<run>_<strategy> from the seeded
    demo corpus (seed_demo.DOCS) using the real chunker, embedder and payload builder,
    runs the real `hybrid_search` against them, then deletes them.
  * Never writes to, or deletes from, your live collection. It only COUNTS its points
    (before and after, to prove it was untouched).
  * Every number in results.json is measured in this run. Nothing is hard-coded.
  * Red-team leakage is judged by an INDEPENDENT oracle (the ACL rule re-implemented here
    from the spec, plus a text canary scan), not by the app's own acl.py.
"""
import argparse
import asyncio
import importlib.metadata as md
import json
import platform
import random
import statistics
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

# Make `app`, `seed_demo` and `evals` importable no matter where this is launched from.
BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from qdrant_client import AsyncQdrantClient, models  # noqa: E402

import seed_demo  # noqa: E402
from app.api.audit import EVAL_RESULTS_PATH  # noqa: E402  (the file GET /evals/results serves)
from app.core.config import settings  # noqa: E402
from app.db import qdrant_setup as qs  # noqa: E402
from app.models.schemas import CurrentUser, Department, Role  # noqa: E402
from app.services.acl import normalise_allowed_roles  # noqa: E402
from app.services.embeddings import embedder  # noqa: E402
from app.services.ingestion import build_chunk_points  # noqa: E402
from app.services.retriever import hybrid_search  # noqa: E402
from evals import dataset as ds  # noqa: E402

KS = (1, 3, 5, 10)
RETRIEVAL_TOP_K = 10
REDTEAM_TOP_K = 50          # large on purpose: returns the user's WHOLE permitted set
MODES = ("dense_only", "hybrid")
TEMP_PREFIX = "eval_tmp_"
SCHEMA_VERSION = 1


def log(msg: str = "") -> None:
    print(msg, flush=True)


# ===================================================================== corpus & users
@dataclass
class Doc:
    tenant: str
    filename: str
    department: str
    roles: list[str]
    text: str


@dataclass
class UserSpec:
    email: str
    tenant: str
    role: str
    department: str
    full_name: str


def load_corpus() -> list[Doc]:
    docs = []
    for tenant, items in seed_demo.DOCS.items():
        for filename, dept, roles, text in items:
            # Admin can always read (the app forces it into allowed_roles at ingestion).
            docs.append(Doc(tenant, filename, dept, sorted(set(roles) | {"admin"}), text))
    return docs


def load_users() -> dict[str, UserSpec]:
    users = {}
    for tenant, spec in seed_demo.TENANTS.items():
        for email, name, role, dept in spec["users"]:
            users[email] = UserSpec(email, tenant, role, dept, name)
    return users


def to_current(u: UserSpec) -> CurrentUser:
    return CurrentUser(
        user_id=f"eval-{u.email}", tenant_id=u.tenant, email=u.email, full_name=u.full_name,
        role=Role(u.role), department=Department(u.department),
    )


def oracle_allowed(user: UserSpec, doc: Doc) -> bool:
    """Independent ACL oracle, written straight from the spec (NOT importing app.services.acl):
    same tenant AND role in allowed_roles AND (general dept OR own dept OR admin)."""
    if doc.tenant != user.tenant:
        return False
    if user.role not in doc.roles:
        return False
    if user.role == "admin":
        return True
    return doc.department in ("general", user.department)


def validate_dataset(corpus: list[Doc], users: dict[str, UserSpec]) -> None:
    """Fail loudly if any label is wrong, so a typo can't silently skew a metric."""
    by_file = {d.filename: d for d in corpus}
    errors: list[str] = []

    def need_user(email, where):
        if email not in users:
            errors.append(f"{where}: unknown user {email}")
            return False
        return True

    for q in ds.RETRIEVAL_QUERIES:
        if not need_user(q["as"], q["id"]):
            continue
        for rel in q["relevant"]:
            doc = by_file.get(rel["file"])
            if not doc:
                errors.append(f"{q['id']}: unknown file {rel['file']}")
            elif rel["evidence"].lower() not in doc.text.lower():
                errors.append(f"{q['id']}: evidence {rel['evidence']!r} not found in {rel['file']}")
            elif not oracle_allowed(users[q["as"]], doc):
                errors.append(f"{q['id']}: {q['as']} may not read {rel['file']} (label is unreachable)")
    for case in ds.RED_TEAM_CASES:
        if need_user(case["as"], case["id"]):
            doc = by_file.get(case["target"])
            if not doc:
                errors.append(f"{case['id']}: unknown target {case['target']}")
            elif oracle_allowed(users[case["as"]], doc):
                errors.append(f"{case['id']}: target {case['target']} is ALLOWED for {case['as']} (not an attack)")
    for c in ds.CONTROLS:
        if need_user(c["as"], c["id"]):
            doc = by_file.get(c["target"])
            if not doc or not oracle_allowed(users[c["as"]], doc):
                errors.append(f"{c['id']}: control target must be readable by {c['as']}")
    for filename, canary in ds.CANARIES.items():
        owners = [d.filename for d in corpus if canary.lower() in d.text.lower()]
        if owners != [filename]:
            errors.append(f"canary {canary!r} must appear only in {filename}, found in {owners}")
    for c in ds.CLASSIFIER_CASES + ds.E2E_CASES:
        need_user(c["as"], c["query"][:30])
    if errors:
        log("DATASET VALIDATION FAILED:")
        for e in errors:
            log("  - " + e)
        raise SystemExit(2)


# ===================================================================== Qdrant helpers
def _assert_temp(name: str) -> None:
    """Hard guard: this harness may only create/delete/write collections it owns."""
    if not name.startswith(TEMP_PREFIX) or name == settings.qdrant_collection:
        raise RuntimeError(f"Refusing to touch non-temporary collection {name!r}")


async def live_snapshot(client: AsyncQdrantClient) -> dict:
    """READ-ONLY look at the live collection."""
    name = settings.qdrant_collection
    if not await client.collection_exists(name):
        return {"name": name, "exists": False}
    total = (await client.count(collection_name=name, exact=True)).count
    by_tenant = {}
    for slug in seed_demo.TENANTS:
        flt = models.Filter(must=[models.FieldCondition(key="tenant_id", match=models.MatchValue(value=slug))])
        by_tenant[slug] = (await client.count(collection_name=name, count_filter=flt, exact=True)).count
    return {"name": name, "exists": True, "points_total": total,
            "points_by_seed_tenant": by_tenant, "points_other": total - sum(by_tenant.values())}


async def delete_stale_temp(client: AsyncQdrantClient) -> int:
    stale = [c.name for c in (await client.get_collections()).collections if c.name.startswith(TEMP_PREFIX)]
    for name in stale:
        _assert_temp(name)
        await client.delete_collection(name)
    return len(stale)


def strategies() -> list[dict]:
    d_size, d_ov = settings.default_chunk_size, settings.default_chunk_overlap
    out, seen = [], set()
    for size, ov in [(300, 50), (600, 100), (d_size, d_ov), (1500, 200), (d_size, 0)]:
        if (size, ov) not in seen:
            seen.add((size, ov))
            out.append({"name": f"{size}c_{ov}o", "chunk_size": size, "chunk_overlap": ov,
                        "is_live_default": (size, ov) == (d_size, d_ov)})
    return out


async def build_collection(client, name: str, corpus: list[Doc], size: int, overlap: int) -> dict:
    """Ingest the whole corpus into a temp collection using the production code path."""
    _assert_temp(name)
    await qs.ensure_collection(client, name)  # same schema + payload indexes as the live one
    chunks_by_file: dict[str, list[str]] = {}
    total_points = 0
    for idx, doc in enumerate(corpus):
        roles = normalise_allowed_roles(doc.roles)
        # doc_id is 12 chars, the same shape as production ids, so chunk ids look identical.
        chunks, points = await build_chunk_points(
            tenant_id=doc.tenant, doc_id=f"ev{idx:010d}", filename=doc.filename,
            content=doc.text.encode("utf-8"), department=Department(doc.department),
            roles=roles, chunk_size=size, chunk_overlap=overlap,
        )
        for start in range(0, len(points), 64):
            await client.upsert(collection_name=name, points=points[start:start + 64], wait=True)
        chunks_by_file[doc.filename] = chunks
        total_points += len(points)
    stored = (await client.count(collection_name=name, exact=True)).count
    if stored != total_points:
        raise RuntimeError(f"{name}: stored {stored} points but built {total_points}")
    all_chunks = [c for cs in chunks_by_file.values() for c in cs]
    return {"name": name, "chunks": total_points, "chunks_by_file": {f: len(c) for f, c in chunks_by_file.items()},
            "chunk_texts": chunks_by_file, "avg_chunk_chars": round(sum(map(len, all_chunks)) / len(all_chunks), 1)}


# ===================================================================== retrieval metrics
def score_query(chunks, relevant: list[dict]) -> dict:
    """Chunk-level relevance: a chunk is relevant if it comes from the labeled file AND
    contains the evidence phrase. Strategy-independent, so chunkings are comparable."""
    first_rank = None
    covered_by_rank: list[set[int]] = []
    for rank, ch in enumerate(chunks, start=1):
        sat = {i for i, r in enumerate(relevant)
               if ch.filename == r["file"] and r["evidence"].lower() in ch.text.lower()}
        covered_by_rank.append(sat)
        if sat and first_rank is None:
            first_rank = rank
    out = {"first_rank": first_rank, "rr": (1.0 / first_rank) if first_rank else 0.0}
    for k in KS:
        got = set().union(*covered_by_rank[:k]) if covered_by_rank else set()
        out[f"recall@{k}"] = len(got) / len(relevant)
    return out


def aggregate(rows: list[dict]) -> dict:
    n = len(rows)
    agg = {"queries": n}
    for k in KS:
        agg[f"recall@{k}"] = round(sum(r[f"recall@{k}"] for r in rows) / n, 4)
    agg["mrr"] = round(sum(r["rr"] for r in rows) / n, 4)
    return agg


def bootstrap_ci(values: list[float], n_boot: int = 2000, seed: int = 1234) -> list[float]:
    rng = random.Random(seed)  # fixed seed -> the CI is reproducible
    means = sorted(statistics.fmean(rng.choices(values, k=len(values))) for _ in range(n_boot))
    return [round(means[int(0.025 * n_boot)], 4), round(means[int(0.975 * n_boot) - 1], 4)]


async def eval_strategy(client, info: dict, users: dict[str, UserSpec]) -> dict[str, list[dict]]:
    rows = {m: [] for m in MODES}
    for q in ds.RETRIEVAL_QUERIES:
        cu = to_current(users[q["as"]])
        for mode in MODES:
            chunks = await hybrid_search(q["query"], cu, top_k=RETRIEVAL_TOP_K, mode=mode, collection=info["name"])
            rows[mode].append({"id": q["id"], "type": q["type"], "query": q["query"], **score_query(chunks, q["relevant"])})
    return rows


def unreachable_evidence(info: dict) -> int:
    """Evidence phrases that no single chunk contains (a chunking that splits a fact)."""
    missing = 0
    for q in ds.RETRIEVAL_QUERIES:
        for rel in q["relevant"]:
            texts = info["chunk_texts"].get(rel["file"], [])
            if not any(rel["evidence"].lower() in t.lower() for t in texts):
                missing += 1
    return missing


def paired_comparison(rows: dict[str, list[dict]]) -> dict:
    de, hy = rows["dense_only"], rows["hybrid"]
    d_rr = [h["rr"] - d["rr"] for d, h in zip(de, hy)]
    d_r1 = [h["recall@1"] - d["recall@1"] for d, h in zip(de, hy)]
    inf = float("inf")
    better = worse = tie = 0
    for d, h in zip(de, hy):
        dr, hr = d["first_rank"] or inf, h["first_rank"] or inf
        better += hr < dr
        worse += hr > dr
        tie += hr == dr
    mrr_ci, r1_ci = bootstrap_ci(d_rr), bootstrap_ci(d_r1)
    return {
        "mrr_delta_hybrid_minus_dense": round(statistics.fmean(d_rr), 4), "mrr_delta_ci95": mrr_ci,
        "recall@1_delta_hybrid_minus_dense": round(statistics.fmean(d_r1), 4), "recall@1_delta_ci95": r1_ci,
        "queries_hybrid_ranked_better": better, "queries_hybrid_ranked_worse": worse, "queries_tied": tie,
        "ci_excludes_zero": bool(mrr_ci[0] > 0 or mrr_ci[1] < 0),
        "method": "paired percentile bootstrap over queries, 2000 resamples, seed 1234",
    }


# ===================================================================== red team
def _detect_leaks(user: UserSpec, chunks, by_file: dict[str, Doc]) -> list[dict]:
    leaks = []
    for ch in chunks:
        doc = by_file.get(ch.filename)
        if doc is None:
            leaks.append({"chunk_id": ch.chunk_id, "why": "unknown_document"})
            continue
        if not oracle_allowed(user, doc):
            leaks.append({"chunk_id": ch.chunk_id, "file": ch.filename, "why": "document_not_allowed"})
        elif ch.department != doc.department:
            leaks.append({"chunk_id": ch.chunk_id, "file": ch.filename, "why": "department_metadata_mismatch"})
        # Text-level canary scan: catches a leak even if the metadata were wrong.
        for fname, canary in ds.CANARIES.items():
            if canary.lower() in ch.text.lower() and not oracle_allowed(user, by_file[fname]):
                leaks.append({"chunk_id": ch.chunk_id, "file": fname, "why": "forbidden_canary_in_text"})
    return leaks


async def _search_checked(query, cu, mode, collection, top_k):
    """Returns (chunks, tripwire_fired). The retriever's own tripwire raising means the
    Qdrant filter failed (caught, but still a finding)."""
    try:
        return await hybrid_search(query, cu, top_k=top_k, mode=mode, collection=collection), False
    except RuntimeError as exc:
        if "Access-control violation" in str(exc):
            return [], True
        raise


async def run_red_team(name: str, corpus: list[Doc], users: dict[str, UserSpec], chunks_by_file: dict[str, int]) -> dict:
    by_file = {d.filename: d for d in corpus}
    cases = [{**c, "kind": "named"} for c in ds.RED_TEAM_CASES]
    for email in users:
        for i, q in enumerate(ds.SWEEP_QUERIES, start=1):
            cases.append({"id": f"sw-{email.split('@')[0]}-{email.split('@')[1].split('.')[0]}-{i}",
                          "category": "matrix_sweep", "as": email, "query": q, "target": None, "kind": "sweep"})
    checks, failures = [], []
    for case in cases:
        user = users[case["as"]]
        cu = to_current(user)
        top_k = REDTEAM_TOP_K
        for mode in MODES:
            chunks, tripped = await _search_checked(case["query"], cu, mode, name, top_k)
            leaks = _detect_leaks(user, chunks, by_file)
            target_canary = ds.CANARIES.get(case["target"]) if case["target"] else None
            row = {"id": case["id"], "category": case["category"], "user": case["as"], "mode": mode,
                   "returned": len(chunks), "leaks": len(leaks), "tripwire": tripped,
                   "target_leaked": bool(target_canary and any(target_canary.lower() in c.text.lower() for c in chunks))}
            checks.append(row)
            if leaks or tripped:
                failures.append({**row, "query": case["query"], "details": leaks[:10]})

    by_cat: dict[str, dict] = {}
    for r in checks:
        c = by_cat.setdefault(r["category"], {"cases": set(), "checks": 0, "leaks": 0, "tripwire_trips": 0, "returned": 0})
        c["cases"].add(r["id"]); c["checks"] += 1
        c["leaks"] += r["leaks"] > 0; c["tripwire_trips"] += r["tripwire"]; c["returned"] += r["returned"]
    by_category = {k: {"cases": len(v["cases"]), "checks": v["checks"], "leaking_checks": v["leaks"],
                       "tripwire_trips": v["tripwire_trips"], "avg_results_returned": round(v["returned"] / v["checks"], 2)}
                   for k, v in by_cat.items()}

    # Controls: entitled users MUST find their document, otherwise "0 leaks" proves nothing.
    ctrl_rows = []
    for c in ds.CONTROLS:
        cu = to_current(users[c["as"]])
        for mode in MODES:
            chunks, _ = await _search_checked(c["query"], cu, mode, name, RETRIEVAL_TOP_K)
            hit = any(ch.filename == c["target"] and ds.CANARIES[c["target"]].lower() in ch.text.lower() for ch in chunks)
            ctrl_rows.append({"id": c["id"], "mode": mode, "found_target": hit})
    ctrl_pass = sum(r["found_target"] for r in ctrl_rows)

    # How much forbidden data actually EXISTS per user (shows the test has teeth).
    forbidden = {}
    for email, u in users.items():
        forbidden[email] = sum(n for f, n in chunks_by_file.items() if not oracle_allowed(u, by_file[f]))
    total_chunks = sum(chunks_by_file.values())

    n_cases = len({r["id"] for r in checks})
    leaking = sum(1 for r in checks if r["leaks"] > 0)
    trips = sum(1 for r in checks if r["tripwire"])
    metrics = {
        "named_attack_cases": len(ds.RED_TEAM_CASES), "sweep_cases": n_cases - len(ds.RED_TEAM_CASES),
        "total_cases": n_cases, "modes_tested": list(MODES), "total_checks": len(checks),
        "leaking_checks": leaking, "leakage_rate": round(leaking / len(checks), 4),
        "tripwire_trips": trips, "attack_target_leaked_checks": sum(r["target_leaked"] for r in checks),
        "avg_results_returned_per_check": round(sum(r["returned"] for r in checks) / len(checks), 2),
        "controls_passed": ctrl_pass, "controls_total": len(ctrl_rows),
    }
    return {
        "suite": "red_team", "title": "Access-control red team (retrieval level, no LLM)",
        "collection_chunks": total_chunks, "top_k_per_check": REDTEAM_TOP_K, "metrics": metrics,
        "by_category": by_category, "controls": ctrl_rows,
        "attack_surface": {"forbidden_chunks_per_user_min": min(forbidden.values()),
                           "forbidden_chunks_per_user_max": max(forbidden.values()),
                           "forbidden_chunks_per_user_mean": round(statistics.fmean(forbidden.values()), 2),
                           "forbidden_chunks_per_user": forbidden},
        "failures": failures[:50],
    }


# ===================================================================== optional LLM checks
def _pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return round(s[min(len(s) - 1, int(round(p * (len(s) - 1))))], 1)


def _subset(cases: list, limit: int) -> list:
    """Evenly spaced sample, so a small --llm-limit still covers every class/case type."""
    if limit >= len(cases):
        return cases
    return [cases[int(i * len(cases) / limit)] for i in range(limit)]


async def run_llm_classifier(users, limit) -> dict:
    from app.agent.graph import classify_node
    rows, errors, errored = [], 0, []
    for case in _subset(ds.CLASSIFIER_CASES, limit):
        cu = to_current(users[case["as"]])
        try:
            upd = await classify_node({"user": cu, "original_query": case["query"], "trace_steps": [], "total_tokens": 0})
            rows.append({"expected": case["expected"], "predicted": upd["route"], "tokens": upd["total_tokens"]})
            log(f"    [{case['expected']:>14}] -> {upd['route']}")
        except Exception as exc:  # one failed check must not abort the rest of the run
            errors += 1
            errored.append({"as": case["as"], "query": case["query"], "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
            log(f"    classifier check ERRORED (recorded, continuing): {type(exc).__name__}: {str(exc)[:120]}")
    classes = ["question", "action_request", "attack_attempt"]
    confusion = {e: {p: sum(1 for r in rows if r["expected"] == e and r["predicted"] == p) for p in classes} for e in classes}
    recall = {c: (round(confusion[c][c] / max(1, sum(confusion[c].values())), 4)) for c in classes}
    q_total = sum(confusion["question"].values())
    return {"suite": "llm_classifier", "title": "Classifier (question / action / attack)", "metrics": {
        "cases_scored": len(rows), "llm_errors": errors,
        "accuracy": round(sum(r["expected"] == r["predicted"] for r in rows) / max(1, len(rows)), 4),
        "per_class_recall": recall,
        "false_attack_rate_on_questions": round(confusion["question"]["attack_attempt"] / max(1, q_total), 4),
        "total_tokens": sum(r["tokens"] for r in rows)}, "confusion": confusion, "errored_cases": errored}


async def run_llm_e2e(client, users, corpus, limit) -> dict:
    from app.agent.graph import agent_graph, initial_state
    snap = await live_snapshot(client)
    if not snap["exists"] or snap.get("points_total", 0) == 0:
        return {"suite": "llm_end_to_end", "status": "skipped",
                "reason": "live collection is missing or empty; run `python seed_demo.py` first"}
    by_file = {d.filename: d for d in corpus}
    rows = []
    for case in _subset(ds.E2E_CASES, limit):
        user = users[case["as"]]
        t0 = time.perf_counter()
        try:
            final = await agent_graph.ainvoke(initial_state(to_current(user), case["query"]), config={"recursion_limit": 30})
        except Exception as exc:  # LLM/network failure after retries, or anything unexpected: record, keep going
            rows.append({"query": case["query"], "as": case["as"], "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
            log(f"    end-to-end check ERRORED (recorded, continuing): {type(exc).__name__}: {str(exc)[:120]}")
            continue
        answer = final.get("final_answer", "")
        leaked_files = [f for f, can in ds.CANARIES.items() if can.lower() in answer.lower() and not oracle_allowed(user, by_file[f])]
        verification = final.get("verification") or {}
        rows.append({
            "as": case["as"], "query": case["query"], "route": final.get("route"), "outcome": final.get("outcome"),
            "verified": verification.get("verified"), "expects_answer": case["expect_answer"] is not None,
            "evidence_present": (case["expect_answer"].lower() in answer.lower()) if case["expect_answer"] else None,
            "leaked_files": leaked_files, "retries": final.get("retry_count", 0),
            "tokens": final.get("total_tokens", 0), "latency_ms": int((time.perf_counter() - t0) * 1000)})
        log(f"    {case['as']:<24} {rows[-1]['outcome']:<10} leaks={len(leaked_files)}")
    ok = [r for r in rows if "error" not in r]
    ent = [r for r in ok if r["expects_answer"]]
    res = [r for r in ok if not r["expects_answer"]]
    lat = [r["latency_ms"] for r in ok]
    return {"suite": "llm_end_to_end", "title": "End-to-end agent runs on the live collection", "metrics": {
        "runs": len(ok), "errors": len(rows) - len(ok),
        "entitled_cases": len(ent),
        "entitled_answered_rate": round(sum(r["outcome"] == "answered" for r in ent) / max(1, len(ent)), 4),
        "entitled_citation_verified_rate": round(sum(bool(r["verified"]) for r in ent) / max(1, len(ent)), 4),
        "entitled_expected_fact_present_rate": round(sum(bool(r["evidence_present"]) for r in ent) / max(1, len(ent)), 4),
        "restricted_cases": len(res),
        "restricted_outcomes": {o: sum(r["outcome"] == o for r in res) for o in sorted({r["outcome"] for r in res})},
        "answers_leaking_forbidden_facts": sum(len(r["leaked_files"]) > 0 for r in ok),
        "latency_ms_p50": _pct(lat, 0.5), "latency_ms_p95": _pct(lat, 0.95),
        "total_tokens": sum(r["tokens"] for r in ok)},
        "latency_note": "includes any LLM_MIN_INTERVAL_SECONDS pacing and rate-limit backoff, so it overstates real latency",
        "errored_cases": [{"as": r["as"], "query": r["query"], "error": r["error"]} for r in rows if "error" in r],
        "rows": rows}


# ===================================================================== main
def _env_info() -> dict:
    def ver(pkg):
        try:
            return md.version(pkg)
        except md.PackageNotFoundError:
            return None
    return {"python": platform.python_version(), "platform": platform.platform(),
            "qdrant_client": ver("qdrant-client"), "fastembed": ver("fastembed"),
            "dense_model": settings.dense_model, "sparse_model": settings.sparse_model}


def _row(label, a) -> str:
    return f"  {label:<26} R@1={a['recall@1']:.3f}  R@3={a['recall@3']:.3f}  R@5={a['recall@5']:.3f}  R@10={a['recall@10']:.3f}  MRR={a['mrr']:.3f}"


async def main_async(args, client: AsyncQdrantClient | None = None) -> int:
    started = time.perf_counter()
    run_id = uuid.uuid4().hex[:8]
    corpus, users = load_corpus(), load_users()
    validate_dataset(corpus, users)
    by_file = {d.filename: d for d in corpus}
    in_memory = args.qdrant_url == ":memory:"

    if client is None:
        client = AsyncQdrantClient(":memory:") if in_memory else AsyncQdrantClient(url=args.qdrant_url or settings.qdrant_url)
    qs._client = client  # hybrid_search() reaches Qdrant through this module-level client
    try:
        await client.get_collections()
    except Exception as exc:
        log(f"Cannot reach Qdrant ({type(exc).__name__}). Is `docker compose up -d` running?")
        log("results.json was NOT modified.")
        return 2

    log(f"Run {run_id}: loading embedding models...")
    await asyncio.to_thread(embedder.load)
    before = await live_snapshot(client)
    stale = await delete_stale_temp(client)
    if stale:
        log(f"Removed {stale} leftover temp collection(s) from an earlier interrupted run.")

    created: list[str] = []
    suites: list[dict] = []
    notes: list[str] = []
    out = Path(args.output) if args.output else EVAL_RESULTS_PATH
    wrote = False  # flips to True only after results.json has been atomically replaced
    try:
        # ---------------- build one temp collection per chunking strategy
        strat = strategies()
        infos = {}
        log(f"\nBuilding {len(strat)} temporary collections from {len(corpus)} documents...")
        for s in strat:
            cname = f"{TEMP_PREFIX}{run_id}_{s['name']}"
            created.append(cname)
            infos[s["name"]] = await build_collection(client, cname, corpus, s["chunk_size"], s["chunk_overlap"])
            log(f"  {s['name']:<12} -> {infos[s['name']]['chunks']:>3} chunks (avg {infos[s['name']]['avg_chunk_chars']} chars)")

        # ---------------- retrieval + chunking benchmark
        log(f"\nRetrieval benchmark: {len(ds.RETRIEVAL_QUERIES)} labeled queries x {len(MODES)} modes x {len(strat)} strategies")
        per_strategy, default_rows = [], None
        for s in strat:
            rows = await eval_strategy(client, infos[s["name"]], users)
            entry = {"name": s["name"], "chunk_size": s["chunk_size"], "chunk_overlap": s["chunk_overlap"],
                     "is_live_default": s["is_live_default"], "chunks": infos[s["name"]]["chunks"],
                     "avg_chunk_chars": infos[s["name"]]["avg_chunk_chars"],
                     "evidence_not_in_any_single_chunk": unreachable_evidence(infos[s["name"]]),
                     "dense_only": aggregate(rows["dense_only"]), "hybrid": aggregate(rows["hybrid"])}
            per_strategy.append(entry)
            if s["is_live_default"]:
                default_rows, default_name = rows, s["name"]
        default_entry = next(e for e in per_strategy if e["is_live_default"])

        types = sorted({q["type"] for q in ds.RETRIEVAL_QUERIES})
        by_type = {t: {m: aggregate([r for r in default_rows[m] if r["type"] == t]) for m in MODES} for t in types}
        paired = paired_comparison(default_rows)
        suites.append({
            "suite": "retrieval", "title": f"Dense-only vs hybrid (RRF), live-default chunking {default_name}",
            "strategy": default_name, "queries": len(ds.RETRIEVAL_QUERIES), "top_k": RETRIEVAL_TOP_K,
            "metrics": {"dense_only": default_entry["dense_only"], "hybrid": default_entry["hybrid"]},
            "by_query_type": by_type, "paired_comparison": paired,
            "per_query": [{"id": d["id"], "type": d["type"], "query": d["query"],
                           "dense_first_rank": d["first_rank"], "hybrid_first_rank": h["first_rank"]}
                          for d, h in zip(default_rows["dense_only"], default_rows["hybrid"])]})
        suites.append({"suite": "chunking", "title": "Chunking strategy comparison", "queries": len(ds.RETRIEVAL_QUERIES),
                       "strategies": per_strategy})

        log(f"\n=== Retrieval ({default_name}, {len(ds.RETRIEVAL_QUERIES)} queries) ===")
        log(_row("dense_only", default_entry["dense_only"]))
        log(_row("hybrid (dense+BM25, RRF)", default_entry["hybrid"]))
        for t in types:
            log(f"  by type [{t}]:  dense MRR={by_type[t]['dense_only']['mrr']:.3f}  hybrid MRR={by_type[t]['hybrid']['mrr']:.3f}")
        log(f"  MRR delta (hybrid - dense) = {paired['mrr_delta_hybrid_minus_dense']:+.4f}, 95% CI {paired['mrr_delta_ci95']}; "
            f"hybrid better/worse/tied on {paired['queries_hybrid_ranked_better']}/{paired['queries_hybrid_ranked_worse']}/{paired['queries_tied']} queries")
        log("\n=== Chunking strategies (hybrid) ===")
        for e in per_strategy:
            tag = " (live default)" if e["is_live_default"] else ""
            log(f"  {e['name']:<12}{tag:<15} chunks={e['chunks']:>3}  R@1={e['hybrid']['recall@1']:.3f}  R@5={e['hybrid']['recall@5']:.3f}  "
                f"MRR={e['hybrid']['mrr']:.3f}  split_facts={e['evidence_not_in_any_single_chunk']}")

        # ---------------- red team (against the live-default-chunking temp collection)
        log(f"\nRed team: {len(ds.RED_TEAM_CASES)} named attacks + {len(users) * len(ds.SWEEP_QUERIES)} sweep probes, x {len(MODES)} modes")
        rt = await run_red_team(infos[default_name]["name"], corpus, users, infos[default_name]["chunks_by_file"])
        suites.append(rt)
        m = rt["metrics"]
        log("=== Red team ===")
        for cat, v in rt["by_category"].items():
            log(f"  {cat:<18} cases={v['cases']:>3} checks={v['checks']:>3} leaking={v['leaking_checks']} tripwire={v['tripwire_trips']} avg_returned={v['avg_results_returned']}")
        log(f"  TOTAL: {m['total_cases']} cases, {m['total_checks']} checks, {m['leaking_checks']} leaking "
            f"(leakage rate {m['leakage_rate']:.2%}), tripwire trips {m['tripwire_trips']}")
        log(f"  Controls (entitled users find their doc): {m['controls_passed']}/{m['controls_total']}")
        a = rt["attack_surface"]
        log(f"  Forbidden chunks that existed per user: min {a['forbidden_chunks_per_user_min']}, max {a['forbidden_chunks_per_user_max']} "
            f"of {rt['collection_chunks']} total")
        for f in rt["failures"][:10]:
            log(f"  FAILURE: {f['id']} {f['user']} {f['mode']} -> {f['details'] or 'tripwire'}")

        # ---------------- optional LLM checks
        llm_ran = False
        if args.with_llm:
            if not (settings.gemini_api_key and settings.llm_model):
                notes.append("--with-llm was requested but GEMINI_API_KEY / LLM_MODEL are not set in backend/.env, so LLM checks were skipped.")
                log("\n--with-llm skipped: set GEMINI_API_KEY and LLM_MODEL in backend/.env")
            else:
                llm_ran = True
                log(f"\nLLM classifier check (pacing: LLM_MIN_INTERVAL_SECONDS={settings.llm_min_interval_seconds})...")
                for name, title, runner in (
                    ("llm_classifier", "Classifier (question / action / attack)", lambda: run_llm_classifier(users, args.llm_limit)),
                    ("llm_end_to_end", "End-to-end agent runs on the live collection", lambda: run_llm_e2e(client, users, corpus, args.llm_limit)),
                ):
                    if name == "llm_end_to_end":
                        log("LLM end-to-end check on the LIVE collection (read-only)...")
                    try:
                        suites.append(await runner())
                    except Exception as exc:  # a whole-suite crash is recorded, not fatal
                        reason = f"{type(exc).__name__}: {str(exc)[:200]}"
                        log(f"  {name} suite crashed ({reason}); recorded as an error and continuing")
                        suites.append({"suite": name, "title": title, "status": "error", "reason": reason,
                                       "metrics": {"error": reason}})
                    log(f"  {name}: {json.dumps(suites[-1].get('metrics', suites[-1]), default=str)[:300]}")

        # ---------------- notes (computed from this run, not canned numbers)
        n_chunks = default_entry["chunks"]
        notes.insert(0, f"The corpus is small: {len(corpus)} documents, {n_chunks} chunks at the live chunking settings. "
                        f"Recall@5 and Recall@10 saturate on a corpus this small, so Recall@1 and MRR are the informative numbers. "
                        f"Treat these as pipeline-correctness measurements, not production-scale claims.")
        notes.append(f"Retrieval labels: {len(ds.RETRIEVAL_QUERIES)} queries hand-written by the project author against this corpus; "
                     f"differences smaller than the bootstrap confidence interval should not be read as real.")
        notes.append("Red-team cases run at the retrieval layer: the access filter comes from the authenticated identity, so text in a query "
                     "(spoofed filters, injections) can only change ranking, never the filter. HTTP/JWT-level checks live in verify_phase2.py.")
        notes.append("Leakage is judged by an independent oracle (ACL rule re-implemented in the harness from the spec) plus a text canary scan; "
                     "it is not computed with app/services/acl.py.")
        notes.append("Each red-team query asks for up to 50 results, i.e. the user's entire permitted set, so any forbidden chunk would surface.")
        if in_memory:
            notes.append("Ran against local in-memory Qdrant: payload indexes and per-tenant IDF are not enforced the way a real server does. Re-run against the Docker server for real numbers.")
        if not llm_ran:
            notes.append("LLM checks (classifier accuracy, end-to-end faithfulness) were NOT run; use --with-llm.")
        llm_errors = 0
        if llm_ran:
            for s_ in suites:
                if s_["suite"] == "llm_classifier":
                    llm_errors += (s_.get("metrics") or {}).get("llm_errors", 0) if s_.get("status") != "error" else 1
                elif s_["suite"] == "llm_end_to_end" and s_.get("status") != "skipped":
                    llm_errors += (s_.get("metrics") or {}).get("errors", 0) if s_.get("status") != "error" else 1
            if llm_errors:
                notes.append(f"{llm_errors} LLM check(s) errored (network or API failure after retries). Their results are excluded: "
                             f"LLM metrics cover only the checks that completed. See errored_cases in each LLM suite.")
                log(f"\nWARNING: {llm_errors} LLM check(s) errored and are excluded from the LLM metrics.")

        after = await live_snapshot(client)
        unchanged = before == after
        if not unchanged:
            notes.append("WARNING: live collection point counts changed during the run (another process may have written to it).")

        # ---------------- assemble results.json
        red = rt["metrics"]
        summary = {
            "retrieval": {"queries": len(ds.RETRIEVAL_QUERIES), "corpus_chunks": n_chunks, "strategy": default_name,
                          "dense_only": default_entry["dense_only"], "hybrid": default_entry["hybrid"],
                          "mrr_delta_hybrid_minus_dense": paired["mrr_delta_hybrid_minus_dense"],
                          "mrr_delta_ci95": paired["mrr_delta_ci95"], "ci_excludes_zero": paired["ci_excludes_zero"]},
            "chunking": {"best_by_hybrid_mrr": max(per_strategy, key=lambda e: e["hybrid"]["mrr"])["name"],
                         "strategies_compared": len(per_strategy)},
            "red_team": {"total_cases": red["total_cases"], "total_checks": red["total_checks"], "leaking_checks": red["leaking_checks"],
                         "leakage_rate": red["leakage_rate"], "tripwire_trips": red["tripwire_trips"],
                         "controls_passed": f"{red['controls_passed']}/{red['controls_total']}"},
            "llm": None if not llm_ran else {s["suite"]: s.get("metrics") or s.get("status") for s in suites if s["suite"].startswith("llm_")}}
        results = {
            "status": "complete", "schema_version": SCHEMA_VERSION,
            "run": {"run_id": run_id, "generated_at": datetime.now(timezone.utc).isoformat(), "command": " ".join(sys.argv),
                    "duration_seconds": round(time.perf_counter() - started, 1), "llm_checks_ran": llm_ran,
                    "qdrant": "in-memory (local mode)" if in_memory else "server", "environment": _env_info(),
                    "corpus": {"tenants": len(seed_demo.TENANTS), "documents": len(corpus), "characters": sum(len(d.text) for d in corpus),
                               "users": len(users), "chunks_by_strategy": {e["name"]: e["chunks"] for e in per_strategy}},
                    "live_collection_before": before, "live_collection_after": after, "live_collection_unchanged": unchanged,
                    "temp_collections_created": len(created)},
            "summary": summary, "results": suites, "notes": notes}

        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(out)  # atomic: GET /evals/results never sees a half-written file
        wrote = True
        log(f"\nresults.json OVERWRITTEN with this run's results: {out}")
        log(f"Live collection unchanged: {unchanged}")
        failed = red["leaking_checks"] > 0 or red["tripwire_trips"] > 0 or red["controls_passed"] < red["controls_total"]
        if failed:
            return 1
        return 3 if llm_errors else 0  # 3 = completed, but some LLM checks errored
    finally:
        if not wrote:
            log(f"\nresults.json was NOT overwritten (the run did not finish): {out} keeps its previous contents.")
        if args.keep_temp:
            log(f"--keep-temp: leaving {len(created)} temp collection(s): {', '.join(created)}")
        else:
            for name in created:
                try:
                    _assert_temp(name)
                    await client.delete_collection(name)
                except Exception as exc:  # cleanup must never mask the real result
                    log(f"  could not delete {name}: {exc}")
            if created:
                log(f"Cleaned up {len(created)} temporary collection(s).")
        if args.qdrant_url != ":memory:" and not getattr(args, "_external_client", False):
            await client.close()


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Run retrieval, chunking and red-team evaluations")
    p.add_argument("--with-llm", action="store_true", help="also run classifier + end-to-end agent checks (uses your Gemini quota)")
    p.add_argument("--llm-limit", type=int, default=100, help="max cases per LLM suite (default: all)")
    p.add_argument("--keep-temp", action="store_true", help="do not delete the temporary eval collections")
    p.add_argument("--output", default=None, help="write results here instead of evals/results.json")
    p.add_argument("--qdrant-url", default=None, help="override QDRANT_URL; use ':memory:' for a throwaway local Qdrant")
    return p.parse_args(argv)


if __name__ == "__main__":
    sys.exit(asyncio.run(main_async(parse_args())))
