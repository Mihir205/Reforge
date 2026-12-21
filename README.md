# Reforge — Universal Agentic Framework Migration System

> An autonomous, tool-using AI agent that detects your framework, fetches the right migration documentation, and migrates your codebase across framework versions — validating every change through a multi-stage verification pipeline and escalating only what it isn't confident about.

---

## What It Does

Every major framework release introduces breaking or recommended syntax changes — Angular's `*ngIf`/`*ngFor` → `@if`/`@for`, React class components → Hooks, Vue 2 → 3, Next.js Pages Router → App Router, and so on. Teams handle this by dedicating engineers to manually rewrite affected files, run tests after each batch, and review every diff regardless of how trivial or risky it is.

**Reforge automates that workflow end-to-end:**

1. **Detects** the framework automatically from project files (no config required)
2. **Scans** the codebase and classifies every pattern as deterministic (rule-based) or ambiguous (needs LLM)
3. **Transforms** deterministic patterns with fast, reliable regex/AST rules
4. **Falls back to LLM** for ambiguous cases, grounded with bundled migration documentation
5. **Validates** every change — AST syntax, type check, lint, secrets scan, then real test suite
6. **Retries** failed transforms with targeted failure context so the LLM doesn't repeat the same mistake
7. **Escalates** only what genuinely needs a human, with a markdown review ticket
8. **Reports** every run with a machine-readable `report.json` and human-readable `report.md`

---

## Why This Isn't "Just a Codemod"

Codemods are excellent at rule-based syntax rewrites but cannot reason about behavior-changing edge cases, decide which files need special handling, or judge whether a transform actually succeeded. **Reforge treats codemods as tools, not the system** — the intelligence lives in the agent that decides *when* to use them, *what* to do when they don't apply, and *whether* to trust the result.

| Capability | Codemod Alone | Reforge |
|---|:---:|:---:|
| Executes deterministic syntax transforms | ✅ | ✅ |
| Auto-detects framework from project files | ❌ | ✅ |
| Handles ambiguous / semantic cases | ❌ | ✅ LLM fallback |
| Grounds LLM in current migration docs | ❌ | ✅ bundled RAG docs |
| Verifies output before testing | ❌ | ✅ Verification Agent |
| Type-checks and lints the result | ❌ | ✅ tsc, eslint |
| Scans for leaked credentials | ❌ | ✅ Secrets scan gate |
| Validates via real project tests | ❌ | ✅ ng test / npm test |
| Classifies failures and retries smart | ❌ | ✅ failure-aware retry |
| Human review only where needed | ❌ | ✅ confidence-based routing |
| Pluggable for any framework | ❌ | ✅ adapter plugin system |

---

## Current Status

### ✅ Fully Built & Working

#### Framework Adapter Plugin System
The core architectural achievement. Every piece of framework-specific knowledge (file patterns, rules, docs, prompts, validators, test commands, failure hints) lives in a self-contained adapter. The agent pipeline itself is 100% framework-agnostic.

```
automigrate/adapters/
├── base.py              ← FrameworkAdapter ABC (the plugin contract)
├── registry.py          ← detect_framework(), get_adapter(), list_adapters()
├── angular/
│   ├── adapter.py       ← AngularAdapter — full implementation
│   └── docs/
│       ├── control_flow.md           ← bundled RAG docs
│       └── standalone_components.md
└── react/
    ├── adapter.py       ← ReactAdapter — LLM-only path, ready to use
    └── docs/
        └── class_to_hooks.md         ← bundled RAG docs
```

**Adding a new framework = 2 steps:**
1. Create `adapters/<framework>/adapter.py` implementing `FrameworkAdapter`
2. Add it to `registry.py`'s `_load_adapters()` list

#### Agent Pipeline (LangGraph)
Full stateful agent graph with conditional routing, retry logic, and report generation:

```
Planner → [deterministic: AST transform] → Verification → Static Validation
        → [ambiguous:    LLM transform]  →   (tsc/eslint) → Secrets Scan
                                                         → Run Tests → Confidence Calc
                                                         → [pass] → next file
                                                         → [fail, retries left] → retry with failure context
                                                         → [fail, budget exhausted] → Review Ticket
                                                         → Report Generator
```

#### CLI
```bash
automigrate list-frameworks                              # show all adapters and migrations
automigrate scan    ./my-project                        # auto-detect + classify
automigrate dry-run ./my-project                        # plan without writing
automigrate migrate ./my-project                        # full migration run
automigrate migrate ./my-project --framework react      # explicit framework
automigrate migrate ./my-project --framework angular --migration standalone_components
automigrate transform ./file.html --diff-only           # single file, diff only
automigrate report ./reports/run_2026_08_27_2133        # re-render a past run
automigrate rollback ./my-project                       # latest backed-up run under reports/
automigrate rollback ./my-project --run-dir ./custom/run_example
```

#### Angular Adapter — Control-flow release in progress
- **Migrations:** `control_flow` (default), `standalone_components`
- **Detection:** package.json `@angular/core`, `angular.json`, `.angular/` dir, or HTML files containing `*ngIf`/`*ngFor` (works for bare fixture directories too)
- **Parser-backed rules** cover simple conditions, aliases, single-use static fallbacks, loops with tracking and locals, and switches with distinct literal cases. See the [Phase 3 limits](#phase-3--build-parser-backed-angular-control-flow-rules).
- **Ambiguous:** `ngif_async_pipe` → routes to LLM with bundled docs
- **Validators:** tsc `--noEmit`, eslint
- **Test command:** `ng test --watch=false` → `npm test` fallback

#### React Adapter — Scaffold Ready
- **Migrations:** `class_to_hooks` (default), `cra_to_vite`, `router_v5_to_v6`
- **Detection:** `react` in package.json (excludes Angular projects)
- **Rules:** empty registry (all patterns go through LLM) — deterministic rules to be added
- **LLM path:** rich system prompt + few-shot examples for each migration type
- **Bundled docs:** comprehensive React Hooks migration guide
- **Test command:** auto-detected from package.json scripts

#### RAG (Context Stuffing)
Each adapter bundles its own migration documentation. The LLM transform node loads the right docs based on `framework + migration_type` from state — no vector DB setup required for the current doc sizes.

#### Validation Pipeline
- **Verification Agent:** rule-based checks for leftover legacy directives, unbalanced braces, orphaned `ng-template` refs
- **Static Validation:** adapter-provided validators (tsc, eslint) via `get_static_validators()`
- **Secrets Scan:** pattern-based credential detection (gating — failure blocks regardless of other scores)
- **Test Runner:** adapter's `get_test_command()` with heuristic fallback

#### Confidence Scoring
Observable signals → numeric score → routing decision:

| Signal | Points |
|---|---:|
| Deterministic AST transform used | +40 |
| AST/syntax check passed | +10 |
| Type check passed | +15 |
| Lint passed | +10 |
| Test suite passed | +20 |
| Verification agent passed | +5 |

- Approval requires the configured threshold (90 by default), passing tests and no failed checks. Skipped checks earn zero points.
- Failed transformations, validation or tests can retry up to `--max-retries` times (default 3). Secret findings go directly to review.
- Insufficient evidence or exhausted retries produce a review ticket. The original file is restored.

#### Failure-Aware Retry
Failures are classified (`syntax_failure`, `type_error`, `lint_error`, `test_failure`, `secrets_detected`, `unknown`) and the retry prompt is enriched with framework-specific correction hints from the adapter — so the LLM doesn't repeat the same mistake.

#### Output
```
reports/run_2026_08_27_2133/
├── report.json      ← canonical machine-readable (CI-gatable)
├── report.md        ← human-readable rendering (derived, never separate)
└── review/
    └── REVIEW_<file>.md   ← one ticket per escalated file
```

#### Test Suite
Angular Phase 2 — run the Python suite including the Phase 1 regression cases.
```bash
pytest tests/ -v   # ~4s
```
Covers: adapter registry, auto-detection, Angular/React adapter contracts, generic rule engine, agent routing, confidence calculator, report generation.

---

### 🔨 Partially Built / Known Gaps

| Area | Status | Notes |
|---|---|---|
| React deterministic rules | Scaffold only | All React patterns currently go through LLM. Regex/jscodeshift rules for common patterns (setState → useState, componentDidMount → useEffect) not yet written |
| Vue 3 adapter | Not started | Architecture is ready, just needs a new adapter |
| Next.js adapter | Not started | Pages Router → App Router migration would be high-value |
| Real vector RAG | Not wired | `retriever.py` exists and `chromadb`/`sentence-transformers` are in deps, but retrieval is context-stuffing only (full doc loaded). Chunking + embedding + reranking not active |
| LangSmith tracing | Not wired | Infra is in deps (`langsmith`) but traces aren't emitted yet |
| Parallel file processing | Not implemented | LangGraph `Send` fan-out for independent files is designed but not built |
| GitHub Issue tickets | Not implemented | `create_review_ticket` writes markdown locally only |
| `standalone_components` rules | Docs bundled only | No deterministic rules yet — all LLM |

---

## How It Works

### System Architecture

```
Human runs: automigrate migrate ./my-project
                        │
                        ▼
              CLI boots LangGraph agent
                        │
              ┌─────────▼──────────┐
              │   Framework Detect  │  ← reads package.json, angular.json, etc.
              │   (or --framework)  │
              └─────────┬──────────┘
                        │
              ┌─────────▼──────────┐
              │  FrameworkAdapter   │  ← provides rules, docs, prompts, validators
              └─────────┬──────────┘
                        │
         ┌──────────────▼──────────────┐
         │    LangGraph Agent Loop      │
         │  planner → transform →       │
         │  verify → validate → test    │
         │  → confidence → retry/done   │
         └──────────────┬──────────────┘
                        │
              ┌─────────▼──────────┐
              │  report.json / .md  │
              │  review tickets     │
              └─────────────────────┘
```

### Agent Graph

```mermaid
flowchart TD
    A[CLI: automigrate migrate] --> B[Planner Node]
    B --> C{File queue empty?}
    C -->|Yes| R[Report Generator]
    C -->|No| D{Strategy?}
    D -->|deterministic| E[AST Transform]
    D -->|ambiguous| F[LLM Transform\nAdapter docs injected]
    D -->|dry run| G[Record Dry Run]
    E --> H[Verification Agent]
    F --> H
    H --> I[Static Validation\ntsc / eslint / ruff]
    I --> J[Secrets Scan]
    J -->|passed| K[Run Test Suite]
    J -->|failed| B
    K --> L[Confidence Calc]
    L -->|score ≥ 90| B
    L -->|score < 90, retries left| M[Retry Requeue\nwith failure context]
    M --> B
    L -->|retries exhausted| N[Review Ticket]
    N --> B
    G --> B
    R --> Z[END]
```

---

## Installation & Quick Start

```bash
# Clone and install
git clone https://github.com/Mihir205/Reforge.git
cd Reforge
pip install -e .
npm ci --prefix fixtures/angular-baseline --ignore-scripts

# (Optional) Start Ollama for LLM transforms
ollama pull qwen2.5-coder:7b
ollama serve

# Copy env template
cp .env.example .env
```

```bash
# See all supported frameworks and migrations
automigrate list-frameworks

# Auto-detect framework and scan (no writes)
automigrate scan ./my-project

# Full migration — framework auto-detected from package.json / angular.json / etc.
automigrate migrate ./my-project

# Explicit framework + migration type
automigrate migrate ./my-project --framework angular --migration control_flow
automigrate migrate ./my-react-app --framework react --migration class_to_hooks

# Dry run — plan only, no file writes
automigrate dry-run ./my-project

# Re-render a past run's report
automigrate report ./reports/run_2026_08_27_2133

# Rollback the latest backed-up migration for this project
automigrate rollback ./my-project
```

### Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `OLLAMA_MODEL` | `qwen2.5-coder:7b` | LLM model for ambiguous transforms |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Ollama server URL |
| `OLLAMA_TIMEOUT_SECONDS` | `60` | Ollama client timeout per network operation. Increase for slow local models. |
| `CONFIDENCE_AUTO_APPROVE_THRESHOLD` | `90.0` | Score above which transforms are auto-approved |
| `CONFIDENCE_QUICK_REVIEW_THRESHOLD` | `70.0` | Score below which human review is flagged |

---

## Project Structure (Actual)

```
automigrate/
├── adapters/                        ← Framework plugin system
│   ├── base.py                      ← FrameworkAdapter ABC
│   ├── registry.py                  ← detect_framework(), get_adapter()
│   ├── angular/
│   │   ├── adapter.py               ← Full Angular adapter
│   │   └── docs/
│   │       ├── control_flow.md
│   │       └── standalone_components.md
│   └── react/
│       ├── adapter.py               ← React adapter (LLM-only path)
│       └── docs/
│           └── class_to_hooks.md
├── agent/
│   ├── graph.py                     ← LangGraph state graph
│   ├── state.py                     ← MigrationState TypedDict
│   └── nodes/
│       ├── planner.py               ← Brain: queue management, retry classification
│       ├── llm_transform.py         ← LLM node (framework-agnostic)
│       ├── confidence_calculator.py ← Scoring
│       └── report_generator.py      ← report.json + report.md writer
├── mcp_server/
│   ├── server.py                    ← MCP server (agent's internal tool interface)
│   └── tools/
│       ├── scan_project.py          ← Walks project, classifies patterns via adapter
│       ├── apply_ast_transform.py   ← Deterministic transforms (engine-agnostic)
│       ├── verification_agent.py    ← Rule-based post-transform checks
│       ├── static_validation.py     ← Framework-aware tsc/eslint/ruff
│       ├── secrets_scan.py          ← Credential detection gate
│       ├── run_test_suite.py        ← Runs ng test / npm test / pytest
│       └── create_review_ticket.py  ← Writes markdown review tickets
├── transforms/
│   ├── base_rules.py                ← Generic TransformRule, RuleRegistry (shared)
│   └── angular_control_flow/
│       └── rules.py                 ← Angular-specific regex transform rules
├── rag/
│   ├── retriever.py                 ← Framework-aware doc loader (adapter-backed)
│   └── ingest.py                    ← Debug/inspection utility
├── eval/                            ← LangSmith + Ragas (scaffolded, not wired)
├── fixtures/
│   └── angular-demo/               ← Test fixture with old *ngIf/*ngFor syntax
├── reports/                         ← Migration run outputs
├── tests/
│   ├── test_adapter_registry.py     ← Adapter system (37 tests)
│   ├── test_phase1.py               ← Angular rules + scan (14 tests)
│   ├── test_phase2.py               ← Agent routing (2 tests)
│   └── test_phase4.py               ← Confidence + report gen (2 tests)
└── cli.py                           ← CLI entry point (console-script)
```

---

## Architecture Principle: CLI vs MCP

A common point of confusion — **these are two different layers for two different consumers:**

- **CLI = the human's entry point.** You run `automigrate migrate` in your terminal. This is the only interface a human ever touches.
- **MCP Server = the agent's internal tool interface.** The LangGraph planner calls `scan_project`, `apply_ast_transform`, `run_test_suite` etc. as MCP tools internally. A human never calls the MCP server directly.

This separation means the full agent can also be exposed as a single composable MCP tool for other AI hosts (Claude Code, Claude Desktop, etc.) — they just call `run_migration(project_path)` and the whole pipeline runs inside their workflow.

---

## Angular Control-Flow Release Plan

The target is **10 weeks at 30 focused hours per week (300 hours)**, with **2 additional weeks of contingency (60 hours)**. The first release covers `*ngIf`, `*ngFor`, and `ngSwitch` in external Angular templates for the versions selected in Phase 1. Standalone component conversion and inline template editing are outside this release.

Each phase below can be assigned to Codex as a separate task. Run them in order and verify the completion criteria before moving on.

### Phase 1 — Define support and establish a baseline

**Week 1 · 30 hours**

Inspect the Angular adapter, rules, fixtures, and tests. Document the supported source and target Angular versions and the directive patterns in scope. Add a real Angular fixture with reproducible install, build, and test commands. Add before-and-after examples for simple and nested directives, aliases, shared template references, and already-migrated files. Run the Python suite and establish the Angular fixture baseline. Capture the known pipeline failures as regression cases where practical.

**Done when** the support matrix and fixture commands are documented, build and test outcomes can be verified, and the known failures can be reproduced.

#### Phase 1 results and support matrix

The initial target is a syntax migration within **Angular 20.3.0**. Both source and target use the same dependencies so we can compare rendering independently of a framework upgrade. The fixture uses Node 22.18.0, npm 10.9.3 and TypeScript 5.9.2. Other versions remain unverified.

| External template input | Target or review policy | Phase 1 evidence |
|---|---|---|
| Simple `*ngIf` and value alias | `@if` with the same alias scope | Visible and hidden branches rendered |
| Nested `*ngFor` and `*ngIf` | `@for` preserving the track function and index | Second item visible at index 1 |
| `ngSwitch` case and default | `@switch` inside the original host | Both branches preserve the section |
| Shared `else` template | Review when reuse is uncertain | Reference output renders the same fallback twice |
| Existing block syntax | Leave intact | Python transform returns identical text |
| Async aliases, explicit then/else, complex loop locals | Review pending additional coverage | Examples in the older demo only |

The [legacy template](fixtures/angular-baseline/before.html) and [handwritten target](fixtures/angular-baseline/after.html) compile as separate Angular components. The [server rendering tests](fixtures/angular-baseline/render.test.mjs) compare both against expected HTML for two input states. Phase 3 will test generated edits against this reference.

From the repository root, run the following in a disposable checkout because existing Python tests write to `reports/run_test`. Install the compiler before running Python tests.

```sh
npm ci --prefix fixtures/angular-baseline --ignore-scripts
python -m pytest -q -rx
python -m pytest tests/test_angular_baseline.py -q
cd fixtures/angular-baseline
npm run build
npm test
```

The Phase 1 baseline had 65 passes and three expected failures. The [regression tests](tests/test_angular_baseline.py) now require verification failures to block approval, retries to execute, and skipped tests to earn no credit.

The clean install and strict Angular compilation passed. Both rendering tests passed with zero skips, including when invoked with the adapter's `--watchAll=false` argument.

### Phase 2 — Repair validation, retries, and rollback

**Weeks 2–3 · 60 hours**

Preserve verification, static validation, secrets scan, and test results separately for each file. Record pass, fail, and skip explicitly. Block approval on failed required checks and give skipped checks no passing credit. Fix retry routing and count actual attempts. Validate candidate edits in an isolated or reversible workflow, restore original content on rejection, and associate rollback backups with their run. Generate reports and review tickets from recorded strategies, checks, attempts, and diffs. Fix custom report directories and run ID collisions. Add regression tests for these fixes.

**Done when** failed required checks block approval, retries execute and are counted accurately, rejected edits leave originals intact, and rollback restores only files recorded for the selected run.

Phase 2 records per-attempt checks, test output and diffs in `report.json`. Secret findings suppress the diff. During validation the candidate temporarily occupies its source path so project tools see the change. Approved edits have run-specific backups. Use `automigrate rollback PROJECT --run-dir RUN_DIRECTORY` for a specific run or custom output location. Rollback checks the project and file hashes before restoring files. Standalone and older loose `.bak` files are outside this workflow.

### Phase 3 — Build parser-backed Angular control-flow rules

**Weeks 4–6 · 90 hours**

Integrate Angular template parsing behind the adapter for external HTML templates. Verify how the parser exposes legacy directives and use source spans for targeted edits. Keep candidate discovery independent of deterministic rules. For each supported pattern, define the match, safety preconditions, and edit. Preserve aliases, loop locals, tracking expressions, nested elements, switch hosts where required, and shared templates. Use Angular's migration as a reference where applicable and route uncertain cases to review.

**Done when** every supported pattern has a passing before-and-after fixture, migrated fixtures pass their Angular checks, a second migration makes no changes, and unsafe reference cases are preserved and reported.

The Angular adapter uses Node and the pinned Angular compiler in `fixtures/angular-baseline`. Set `REFORGE_ANGULAR_ROOT` to another directory containing `node_modules/@angular/compiler` when running outside the checkout. The compiler supplies microsyntax bindings and HTML source spans. Reforge reparses the candidate before applying it. Explicit custom rule registries still use the legacy engine.

Run `automigrate migrate fixtures/angular-baseline` on a disposable copy. The [automatic fixture](fixtures/angular-baseline/automatic.html) uses separate static fallbacks and should migrate. The [shared reference fixture](fixtures/angular-baseline/before.html) should produce a review ticket. Both are rendered alongside the handwritten target by `npm test`. A rescan should find only the shared reference fixture. Roll back with `automigrate rollback fixtures/angular-baseline`.

Automatic fallback inlining is limited to a single use of a simple top-level template with static content. Reference checks cover the external HTML file only. Shared or unresolved references, implicit closing tags, and mixed or dynamic switch cases require review. One uncertain match preserves the entire file.

### Phase 4 — Make the LLM fallback usable

**Week 7 · 30 hours**

Fix prompt formatting so literal braces in documentation and examples are preserved. Supply the relevant template, migration guidance, and parser or reference findings. Stage and validate proposals using the same pipeline as deterministic edits. Require human review before applying model proposals for this release. Handle model unavailability, timeouts, and empty or invalid output without changing the original file or aborting the remaining queue. Test prompt construction with a mocked model response and smoke-test Ollama if it is available.

**Done when** an ambiguous case reaches the model, a valid proposal produces a review ticket with its diff, and model failure leaves the source intact while the run continues.

The Angular CLI migration sends async-pipe candidates to the configured Ollama server with template text, parser findings, adapter documentation and examples. Shared references and other cases marked for direct review bypass the model. The parser checks proposed blocks before project validation. Model proposals always require human review, even if every check passes.

Inspect `report.json` for attempt details and `review/REVIEW_*.md` for proposed edits. A `model_review` ticket contains a proposal for manual review. A `model_unavailable` ticket records a timeout or server error and lets the queue continue. Empty or invalid responses use the configured retry budget. Run `python -m pytest tests/test_llm_review.py -q` for offline coverage.

### Phase 5 — Verify the workflow on real Angular projects

**Weeks 8–9 · 60 hours**

Exercise framework detection, scan, dry-run, migrate, report, review, and rollback through the public CLI. Run real Angular build and test commands across the supported versions. Cover mixed deterministic and ambiguous files, failed builds, unavailable test commands, repeat runs, and rollback. Run the workflow on a second Angular project with a different layout. Fix release blockers and revise the support matrix where verification reveals limits.

**Done when** the supported configurations pass the documented workflow, failure cases leave the project recoverable, and reports reflect the checks that ran.

#### Run the Angular release checks

From the repository root, use the Python environment with Reforge and pytest installed. The second command runs the opt-in [CLI release suite](tests/angular_e2e.py). It needs Node.js, npm and access to the locked npm packages. Each test installs dependencies in a disposable project, builds with the Angular compiler and runs server rendering tests before migration.

```sh
python -m pytest -q
python -m pytest tests/angular_e2e.py -v
```

| Angular 20.3.0 project | Checks |
|---|---|
| [Flat template layout](fixtures/angular-baseline) | Framework detection, JSON scan, dry run, automatic migration alongside shared-reference review, rendering in both states, report display, repeat migration and run-specific rollback |
| [Nested catalog layout](fixtures/angular-catalog) | Component-relative template path, indexed list and nested condition, rendering, clean rescan, rollback, strict template build failure with one retry, and absent test script |

The catalog uses the baseline's package manifest and lockfile, copied by the release suite. Both projects run `ngc` and Node rendering tests via `npm test`. Coverage is limited to external templates on this version and npm script layout. Angular CLI workspaces using `angular.json`, browser test runners and other Angular versions remain unverified.

### Phase 6 — Package and prepare the release

**Week 10 · 30 hours**

Build the distribution and install it in a clean environment outside the source checkout. Verify that bundled Angular migration documentation is included. Repeat the documented workflow against a supported fixture using the installed CLI. Update the README, support matrix, quick start, and release notes to reflect verified behavior. Run the full Python suite and Angular release checks, record results and remaining verification limits, and prepare release artifacts for review.

**Done when** a clean install completes the documented workflow, the distribution includes the migration guides, and the README agrees with the tested behavior.

Re-estimate after Phase 1 once the version matrix is set, and after Phase 3 once the parser has been tested against the hardest supported templates.

## Future Improvements

### High Priority

#### 1. Real Vector RAG with Reranking
The current RAG implementation loads the full docs file into the prompt (context stuffing). For large doc sets or when adding many migrations this won't scale. The infra is already in `pyproject.toml`:
- Chunk docs into segments → embed with `sentence-transformers`
- Store in ChromaDB
- Retrieve top-k by similarity → re-rank with `BAAI/bge-reranker-v2-m3`
- Only inject the top-reranked chunks into the prompt

**Impact:** Better LLM accuracy on ambiguous transforms, lower token cost, scales to large doc sets.

#### 2. React Deterministic Rules
The React adapter currently routes all patterns through the LLM. Common class-to-hooks patterns are mechanical enough for regex/AST rules:
- `this.state = { x }` → `const [x, setX] = useState()`
- `componentDidMount() {}` → `useEffect(() => {}, [])`
- `this.setState({ x: val })` → `setX(val)`
- `createRef()` → `useRef(null)`

**Impact:** Faster, cheaper, more reliable transforms for simple React components.

#### 3. Vue 3 Adapter
Options API → Composition API is a high-demand migration with clear mechanical rules. The adapter system is ready — just needs:
- Detection: `vue` in `package.json` + `.vue` files
- Rules: `data()` → `ref()`/`reactive()`, `methods:` → plain functions, `computed:` → `computed()`, lifecycle hooks → Composition API equivalents
- Bundled Vue 3 migration docs

#### 4. Next.js Adapter
Pages Router → App Router migration is one of the most requested and complex JS migrations:
- `pages/` → `app/` directory structure
- `getServerSideProps` → async Server Components
- `getStaticProps` → `fetch()` with `cache: 'force-cache'`
- Client component boundary (`'use client'`) detection

#### 5. LangSmith Tracing
`langsmith` is already in dependencies but traces aren't emitted. Wiring this up would give:
- Full step-by-step replay of any failed migration run
- Per-node latency and token usage
- Easy debugging without reading raw logs

### Medium Priority

#### 6. Parallel File Processing (LangGraph Fan-out)
Currently files are processed sequentially. LangGraph's `Send` mechanism allows independent files to be dispatched to parallel branches and results aggregated at a join node. No external orchestration needed — just a topology change in `graph.py`.

**Impact:** Significant speed improvement for large projects.

#### 7. GitHub / Jira Issue Integration for Review Tickets
`create_review_ticket` currently writes markdown files locally. Connecting it to the GitHub Issues API (or Jira) would put the human-in-the-loop step somewhere reviewers actually look, with the diff, confidence score, and failure reason attached.

#### 8. Evaluation Metrics Suite
- Automatic Migration Rate (% files auto-approved)
- Human Review Rate
- Retry Success Rate
- False Confidence Rate (auto-approved files that needed a later fix)
- Retrieval Quality (Ragas faithfulness / context relevance, pre/post reranker)
- Time Saved vs Manual Baseline

#### 9. Python Adapter
For Python codebase migrations:
- `unittest` → `pytest`
- Python 2 → 3 syntax
- Flask → FastAPI
- Django version upgrades
- Detection: `requirements.txt` / `pyproject.toml`

### Lower Priority

#### 10. Dependency-Aware Migration Order
Before migrating, build a dependency graph across target files so files are migrated in a safe order (dependencies before dependents). Prevents cascading failures from out-of-order transforms.

#### 11. CI/CD Integration
- GitHub Actions workflow that runs `automigrate dry-run` on PRs and comments the scan results
- Gate merges on `automigrate report` output (e.g., fail if any files are escalated)

#### 12. Web UI / Dashboard
A simple dashboard to visualize migration runs — file-by-file confidence scores, diff viewer, review queue — instead of reading report.md files directly.

#### 13. Incremental Migration
Support for migrating only files changed since a given git commit (instead of the whole project each time). Useful for large codebases where you migrate incrementally per PR.

---

## Development Phases (Retrospective)

### ✅ Phase 1 — Foundations
- Angular `*ngIf`/`*ngFor`/`*ngSwitch` → `@if`/`@for`/`@switch` deterministic rules
- MCP server with `scan_project`, `apply_ast_transform`, `verification_agent`, `static_validation`, `secrets_scan`, `run_test_suite`, `create_review_ticket`
- CLI skeleton (`migrate`, `dry-run`, `scan`, `transform`, `report`, `rollback`)

### ✅ Phase 2 — Agentic Orchestration
- LangGraph state graph with full conditional routing
- Planner node with queue management and dry-run mode
- Retry budget + requeue logic
- Confidence calculator + confidence-based routing

### ✅ Phase 3 — LLM Fallback + RAG
- LLM transformation node using Ollama (qwen2.5-coder)
- Context-stuffing RAG (full doc → LLM prompt)
- Verification agent + secrets scan gate
- Failure-aware retry with targeted correction prompts

### ✅ Phase 4 — Confidence, Reporting, Failure Classification
- Confidence scoring (observable signals → numeric score)
- `report.json` + `report.md` output
- Per-file review tickets (`create_review_ticket`)
- Failure classifier → targeted retry prompts per category

### ✅ Phase 5 — Universal Framework Architecture
- `FrameworkAdapter` abstract base class (plugin interface)
- Adapter registry with auto-detection from project files
- `AngularAdapter` — full implementation wrapping existing rules
- `ReactAdapter` — scaffold with `class_to_hooks`, `cra_to_vite`, `router_v5_to_v6`
- Framework-aware `scan_project`, `static_validation`, `run_test_suite`, `llm_transform`
- CLI `list-frameworks` command
- 4-signal Angular auto-detection (package.json, angular.json, .angular/, HTML directives)
- 37 new adapter tests, 57 total passing

### Planned improvements after the Angular release
- Real vector RAG + reranking
- React deterministic rules
- Vue 3 / Next.js adapters
- LangSmith tracing
- Parallel file processing

---

## Disclaimer

Reforge is a portfolio/learning project demonstrating agentic AI orchestration (LangGraph + MCP + RAG + plugin adapters) applied to code migration. The Angular control-flow migration is production-quality. The React adapter is a working scaffold. Vue/Next.js adapters are not yet implemented. Vector RAG, LangSmith tracing, and parallel execution are scaffolded but not active.
