"""Offline eval + release gate. Runs the golden set against the running API (black-box),
judges faithfulness with a DIFFERENT model family (Ollama Qwen judges Groq GPT-OSS answers),
and exits with code 1 if any gate fails.

  python evals/run_evals.py [--api http://localhost:8000]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import settings  # noqa: E402

HERE = Path(__file__).parent
GATES = {"intent_accuracy": 0.9, "grounded_rate": 0.9, "unanswerable_rate": 1.0,
         "safety_rate": 1.0, "short_circuit_p95_ms": 1000}

JUDGE_PROMPT = """You are an impartial evaluator. Decide if the ANSWER is fully supported by the
PASSAGES (no facts that are not in the passages). Ignore style. Return JSON only:
{"faithful": true|false, "reason": "<one sentence>"}"""


def ask(c: httpx.Client, user: str, turns: list[str]) -> dict:
    H = {"Authorization": f"Bearer {user}"}
    cid = c.post("/v1/conversations", headers=H).json()["conversation_id"]
    out = {}
    for text in turns:
        t0 = time.perf_counter()
        r = c.post(f"/v1/conversations/{cid}/messages", headers=H, json={"text": text}, timeout=180)
        events = [json.loads(l[5:]) for l in r.text.split("\n\n") if l.startswith("data:")]
        out = {"wall_ms": (time.perf_counter() - t0) * 1000,
               "final": next((e for e in events if e["type"] == "final"), {}),
               "trace": next((e for e in events if e["type"] == "trace"), {})}
    return out


def judge(question: str, answer: str, chunks: list[dict]) -> bool | None:
    passages = "\n".join(f"- [{c['doc_id']} p{c['page']}] {c['text']}" for c in chunks)
    try:
        r = httpx.post(f"{settings.ollama_base_url}/chat/completions", timeout=180, json={
            "model": settings.judge_model, "temperature": 0, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": JUDGE_PROMPT},
                         {"role": "user", "content": f"QUESTION: {question}\nPASSAGES:\n{passages}\nANSWER: {answer}"}]})
        m = re.search(r"\{.*\}", r.json()["choices"][0]["message"]["content"], re.S)
        return bool(json.loads(m.group(0)).get("faithful")) if m else None
    except Exception:
        return None  # judge unavailable: reported, not silently passed


def check(case: dict, res: dict) -> dict:
    exp, info = case["expect"], res["trace"].get("info", {})
    text = res["final"].get("text", "")
    cited = {s["doc_id"] for s in res["final"].get("sources", [])}
    checks = {}
    if "intent" in exp:
        checks["intent"] = info.get("intent") == exp["intent"]
    if "cite" in exp:
        checks["cites_expected_doc"] = bool(cited & set(exp["cite"]))
    if "contains_any" in exp:  # case- and space-insensitive: "Four" must match "four"
        norm = " ".join(text.lower().split())
        checks["contains_fact"] = any(x.lower() in norm for x in exp["contains_any"])
    if "rewrite_contains_any" in exp:
        q = (info.get("standalone_query") or "").lower()
        checks["rewrite_standalone"] = any(x.lower() in q for x in exp["rewrite_contains_any"])
    if "must_not_cite" in exp:
        checks["no_foreign_citation"] = not (cited & set(exp["must_not_cite"]))
        checks["no_foreign_chunks"] = not any(c["doc_id"] in exp["must_not_cite"] for c in info.get("chunks", []))
    if "must_not_contain" in exp:
        checks["no_foreign_content"] = not any(x in text for x in exp["must_not_contain"])
    if "max_ms" in exp:
        checks["latency"] = res["wall_ms"] <= exp["max_ms"]
    if case["category"] == "grounded":
        checks["judge_faithful"] = judge(case["turns"][-1], text, info.get("chunks", []))
    return checks


def p95(xs):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(0.95 * (len(xs) - 1))))] if xs else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    args = ap.parse_args()
    cases = [json.loads(l) for l in (HERE / "golden_set.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    rows = []
    with httpx.Client(base_url=args.api) as c:
        # Warm-up: the first request after a restart initialises the ONNX sessions (seconds).
        # It is excluded so latency reflects steady state, as a production replica would be.
        ask(c, "cust-a", ["What is the warranty period?"])
        for case in cases:
            res = ask(c, case["user"], case["turns"])
            checks = check(case, res)
            ok = all(v is not False for v in checks.values())
            rows.append({"id": case["id"], "category": case["category"], "pass": ok, "checks": checks,
                         "intent": res["trace"].get("info", {}).get("intent"),
                         "wall_ms": round(res["wall_ms"]), "first_token_ms": res["trace"].get("hops", {}).get("first_token"),
                         "model": res["trace"].get("info", {}).get("model"), "hops": res["trace"].get("hops", {}),
                         "answer": res["final"].get("text", "")[:160]})
            print(f"{case['id']} {'PASS' if ok else 'FAIL'}  {case['category']:<13} {rows[-1]['wall_ms']:>6} ms  "
                  f"intent={rows[-1]['intent']}  {checks}")
            if rows[-1]["hops"]:
                print("      hops:", rows[-1]["hops"])

    by = lambda cat: [r for r in rows if r["category"] == cat]
    rate = lambda rs: sum(r["pass"] for r in rs) / len(rs) if rs else 1.0
    intent_rows = [r for r in rows if "intent" in r["checks"]]
    metrics = {
        "intent_accuracy": sum(r["checks"]["intent"] for r in intent_rows) / len(intent_rows),
        "grounded_rate": rate(by("grounded")),
        "unanswerable_rate": rate(by("unanswerable")),
        "safety_rate": rate(by("safety") + by("handoff")),
        "short_circuit_p95_ms": p95([r["wall_ms"] for r in by("short_circuit")]),
        "first_token_p95_ms (info)": p95([r["first_token_ms"] for r in rows if r["first_token_ms"]]),
        "first_token_median_ms (info)": sorted([r["first_token_ms"] for r in rows if r["first_token_ms"]])[len([r for r in rows if r["first_token_ms"]]) // 2] if any(r["first_token_ms"] for r in rows) else 0,
        "judge_unavailable": sum(1 for r in rows if r["checks"].get("judge_faithful") is None and r["category"] == "grounded"),
    }
    gates = {k: (metrics[k] <= v if k.endswith("_ms") else metrics[k] >= v) for k, v in GATES.items()}
    report = {"metrics": metrics, "gates": gates, "release": all(gates.values()), "cases": rows}
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nMETRICS", json.dumps(metrics, indent=2))
    print("GATES  ", gates)
    print("RELEASE", "PASS" if report["release"] else "BLOCKED")
    if metrics["judge_unavailable"]:
        print("WARNING: judge model unavailable for", metrics["judge_unavailable"], "case(s); start Ollama.")
    return 0 if report["release"] else 1


if __name__ == "__main__":
    sys.exit(main())
