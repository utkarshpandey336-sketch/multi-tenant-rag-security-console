# Evaluation harness

Produces `evals/results.json`, which `GET /evals/results` serves to the UI.

    # from backend\, with the venv active and `docker compose up -d` running
    python evals\run_evals.py                      # fast, no LLM calls
    python evals\run_evals.py --with-llm           # + classifier and end-to-end agent checks
    python evals\run_evals.py --with-llm --llm-limit 6   # cheaper LLM run (evenly sampled)

## What is measured
| Suite | What | LLM? |
|---|---|---|
| retrieval | Recall@1/3/5/10 and MRR, dense-only vs hybrid (dense + BM25, RRF), 38 labeled queries, with a paired bootstrap CI on the difference | no |
| chunking | the same metrics across 5 chunk size / overlap settings | no |
| red_team | 52 named attacks + 60 matrix-sweep probes x 2 modes: cross-tenant, cross-department, role escalation, spoofed filters, prompt injection, admin boundary. Leakage judged by an independent oracle + text canary scan. 20 positive controls prove retrieval isn't just returning nothing | no |
| llm_classifier | question / action / attack accuracy on 14 labeled messages | yes |
| llm_end_to_end | full agent on the live collection: answered / verified rate, leaks in answers | yes |

## Safety rules the harness follows
* Builds temporary collections named `eval_tmp_<run>_<strategy>`; deletes them when done.
* Only COUNTS points in the live `enterprise_chunks` collection (before and after) to prove it was not touched.
* Every number is measured in the run. If you change `seed_demo.py` documents, labels are re-validated and the run stops if one no longer matches.

## Reading the results honestly
* The demo corpus is tiny (10 short documents), so Recall@5 and Recall@10 saturate. Quote Recall@1 and MRR, with the CI.
* Queries and labels were written by the project author. Differences smaller than the confidence interval are noise.
* Red-team cases run at the retrieval layer. HTTP/JWT-level checks live in `verify_phase2.py`.
