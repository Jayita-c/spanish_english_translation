<div align="center">

# 🌎 Spanish Translation Workflow

### Production-grade English → Spanish localization for product catalogs

**Low-latency • Cache-accelerated • Quality-evaluated • Fully observable**

![Status](https://img.shields.io/badge/status-reference_implementation-success)
![Models](https://img.shields.io/badge/models-Gemini_2.5_Flash_·_Flash--Lite_·_Pro-4285F4)
![Runtime](https://img.shields.io/badge/runtime-aiohttp_async-009688)
![Cache](https://img.shields.io/badge/cache-memory_%2B_SQLite-orange)
![Eval](https://img.shields.io/badge/quality-LLM--as--judge-purple)

</div>

---

## 🔴 The Business Problem

> Companies running global catalogs are **tired of bolting on Google Translate** — paying per-character for a black box they can't tune, can't measure, and can't trust on brand-specific terminology.

A leading home improvement retailer needed to localize **large English product catalogs into Spanish** — titles, descriptions, and attribute bullets — for their Mexico and US-Hispanic storefronts. Off-the-shelf machine translation kept falling short:

```
┌─────────────────────────────────────────────────────────────────────┐
│  ❌  WHAT GENERIC TRANSLATION GETS WRONG                              │
├─────────────────────────────────────────────────────────────────────┤
│                                                                       │
│  🐌  Latency      Unpredictable, no SLA, no caching control          │
│  💸  Cost         Pay-per-character with zero reuse on repeat text    │
│  🗣️  Nomenclature Ignores company/industry-specific product terms     │
│  🙈  Observability Black box — no metrics, no hit rates, no insight   │
│  ❓  Quality      No way to score or trust output at scale            │
│                                                                       │
└─────────────────────────────────────────────────────────────────────┘
```

### ✅ What this workflow delivers instead

| Generic translation | → | **This workflow** |
|---|:---:|---|
| 🐌 Unpredictable latency | → | ⚡ **Two-tier cache**, sub-second on repeat content |
| 💸 Pay for every character | → | 💰 **Memory + SQLite cache** — repeat text is free |
| 🗣️ Wrong product terminology | → | 🎯 **Prompt-tuned** on the client's catalog nomenclature |
| 🙈 Black-box, no metrics | → | 📊 **End-to-end observability** — live hit rates & stats |
| ❓ Unverifiable quality | → | 🧪 **LLM-as-judge evaluation** scoring every translation |

---

## 🏗️ How It Works

A real-time async service sits in front of Gemini with a **two-tier cache**. Identical or previously-seen catalog text never hits the model twice.

```mermaid
flowchart LR
    A["📥 Translate<br/>request"] --> B{"⚡ Memory<br/>cache?"}
    B -- "HIT (µs)" --> R["✅ Spanish<br/>text"]
    B -- "miss" --> C{"💾 SQLite<br/>cache?"}
    C -- "HIT (ms)" --> R
    C -- "miss" --> D["🤖 Gemini 2.5<br/>Flash"]
    D --> E["💾 Persist +<br/>warm memory"]
    E --> R

    style A fill:#e3f2fd,stroke:#1976d2
    style R fill:#e8f5e9,stroke:#388e3c
    style D fill:#fff3e0,stroke:#f57c00
    style B fill:#f3e5f5,stroke:#7b1fa2
    style C fill:#f3e5f5,stroke:#7b1fa2
```

**Three execution modes, one nomenclature-tuned prompt:**

```
   ┌──────────────────┐   ┌──────────────────┐   ┌──────────────────┐
   │ ⚡ REAL-TIME      │   │ 📦 BATCH         │   │ 🧪 EVALUATION    │
   │                  │   │                  │   │                  │
   │ aiohttp + Gemini │   │ Vertex AI batch  │   │ LLM-as-judge     │
   │ cached HTTP API  │   │ jobs for bulk    │   │ scores 1–5 per   │
   │ single + batch   │   │ catalog loads    │   │ translation      │
   └──────────────────┘   └──────────────────┘   └──────────────────┘
   For storefronts &       For overnight          For trust, drift
   on-demand requests      catalog refreshes       detection & QA
```

---

## 📊 End-to-End Observability

No black box. The service tracks every request and exposes live operational metrics — so you can prove the cache is working and watch cost drop in real time.

```mermaid
flowchart TD
    subgraph Live Metrics
    M1["📈 cache_hit_rate"]
    M2["💾 db_hit_rate"]
    M3["🔢 total_requests"]
    M4["🏆 top translations"]
    M5["⚠️ error count"]
    end
    H["GET /stats"] --> M1 & M2 & M3 & M4 & M5
```

| Endpoint | Method | What it gives you |
|----------|:------:|-------------------|
| `/translate` | `POST` | Translate a single text |
| `/translate-batch` | `POST` | Translate a list of texts |
| `/health` | `GET` | 💚 Health check + cache size |
| `/stats` | `GET` | 📊 Hit rates, request counts, top translations |
| `/clear-cache` | `POST` | 🧹 Reset memory (and optionally DB) cache |
| `/export-cache` | `GET` | 📤 Export the translation cache as JSON |

---

## 🧪 Quality, Measured — Not Assumed

Every model's output is graded **1–5 by an LLM-as-judge** on accuracy, terminology, naturalness, and e-commerce style — turning "looks fine" into a number you can track.

```
  Sample evaluation (5 product descriptions, score out of 5)

  gemini-2.5-flash-lite  ●●●●●  5.0  ████████████████████  perfect
  gemini-2.5-flash       ●●●●●  5.0  ████████████████████  perfect
  gemini-2.5-pro         ●●●●○  4.4  █████████████████░░░  see ⚠️ below
```

> ⚠️ **Why evaluation matters:** the judge caught `gemini-2.5-pro` mistranslating **"over-ear"** as *"supraaural" (on-ear)* — a silent product-spec error a human reviewer would likely miss at catalog scale. **This is exactly the failure mode generic translation hides.**

Per-model summaries with judge explanations live in
[`results/translation_evaluation_summaries/`](results/translation_evaluation_summaries/).

---

## ⚡ Latency Benchmarks

**36 tests** across **3 models × 4 prompt sizes**. Full analysis in
[`reports/Gemini_Model_Latency_Benchmark_Report.pdf`](reports/Gemini_Model_Latency_Benchmark_Report.pdf).

```
  Avg latency (lower = faster)        ms ──▶

  gemini-2.5-flash-lite   ~2,012 ms   ███░░░░░░░░░░░░░░░░░░  🥇 real-time
  gemini-2.5-flash        (balanced)  █████░░░░░░░░░░░░░░░░  🥈 SLA batches
  gemini-2.5-pro         ~17,513 ms   ████████████████████  🥉 quality-critical
```

| Model | Avg latency | Best for |
|-------|------------:|----------|
| 🥇 **gemini-2.5-flash-lite** | **~2,012 ms** | Real-time, high-volume storefront translation |
| 🥈 **gemini-2.5-flash** | balanced | Batch translation with SLAs (23 ms std dev on short prompts) |
| 🥉 **gemini-2.5-pro** | ~17,513 ms | Quality-critical, latency-tolerant work |

---

## 📂 What's in the Repo

```
spanish-translation-workflow/
│
├── code/
│   └── translation_server_async.py    ⚡ Real-time cached translation API
│
├── notebooks/
│   ├── batch_mode_translation.ipynb              📦 Batch — base example
│   ├── batch_mode_translation_v4.ipynb           📦 Batch — Vertex AI jobs
│   ├── batch_mode_translation_evaluation_benchmark.ipynb  🧪 Quality eval
│   ├── prompt_caching.ipynb                       💰 Prompt-caching experiments
│   └── latency_test.ipynb                         ⚡ Latency harness
│
├── data/
│   ├── product_attributes.csv         🗂️ Sample attribute records (anonymized)
│   └── product_descriptions.csv       🗂️ Sample descriptions (anonymized)
│
├── reports/
│   └── Gemini_Model_Latency_Benchmark_Report.pdf  📑 Full benchmark write-up
│
└── results/
    ├── gemini_latency_benchmark_*.json            📊 Raw latency data
    ├── gemini_latency_experiment_b_mx_*.json      📊 Caching experiment (MX)
    └── translation_evaluation_summaries/          🧪 Per-model judge scores
```

---

## 🚀 Quick Start

```bash
# 1. Install
pip install aiohttp aiohttp_cors google-genai python-dotenv aiosqlite

# 2. Configure
cp .env.example .env
#    → edit .env and set GEMINI_API_KEY

# 3. Run
python code/translation_server_async.py
#    → serving on http://localhost:5000
```

```bash
# Translate a single string
curl -X POST http://localhost:5000/translate \
  -H "Content-Type: application/json" \
  -d '{"text": "Premium Wireless Headphones with Active Noise Cancellation"}'

# Watch the cache work
curl http://localhost:5000/stats
```

### 🔧 Notebook configuration

The Vertex AI batch notebook reads its GCP project and bucket from placeholders —
replace them before running:

- `PROJECT_ID` → `your-gcp-project-id`
- `BUCKET_URI` / `BUCKET_NAME` → `your-translation-bucket`

API keys are read from environment variables / Colab `userdata`. No credentials are
stored in this repo — use [`.env.example`](.env.example) as your template and keep
your real `.env` private.

---

## 🔒 Confidentiality

This repository has been anonymized for external sharing. All client-specific
identifiers (project names, storage buckets, branded URLs, and brand styling) have
been replaced with neutral placeholders. The client is referred to only in generic
terms — *a leading home improvement retailer*.
