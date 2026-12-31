# Reforge — Application migration

Reforge is a Python CLI for [Angular dependency upgrades](#automatic-angular-upgrades) and Angular template, standalone and API migrations. This checkout also includes [React and Vue upgrade plugins](#react-and-vue-upgrades). Install from the repository to use them.

[Release notes](RELEASE_NOTES.md) · [Support matrix](#cross-framework-validation) · [Angular release checks](#run-the-angular-release-checks)

## Release completion roadmap

**v1.0 remains blocked.** Validate 40 independent applications, verify Docker isolation on the selected workflows, resolve compatibility issues found during testing and demonstrate at least 90% verified migration coverage. Keep the scope to Angular, React, Vue and Preact.

**Estimated effort is 10 weeks (300 hours)** for one developer working 30 hours per week. Allow another 4–6 weeks if independent testing reveals major compatibility issues. Week 10 is the release decision point.

| Phase | Timeline | Work and completion criteria |
| --- | --- | --- |
| 1. Select independent applications | Week 1 · 30 hours | Review the [40 candidates](tests/release/candidate-audit.json), starting with the 12 that passed initial screening. Replace unsuitable projects and reserve additional unseen examples. Select ten runnable applications per framework from distinct repositories. Pin revisions, reproduce baseline builds and freeze eligible cases and expected outcomes before migration. |
| 2. Complete Angular Docker isolation | Week 2 · 30 hours | Run Angular 16–20 upgrades with compatible Node.js versions inside Docker. Isolate dependency installation, builds and tests. Restrict network access and commands, inject failures and verify recovery. Demonstrate isolated testing for the documented upgrade paths across all four frameworks. |
| 3. Run independent migrations | Weeks 3–4 · 60 hours | Migrate all 40 applications. Compare builds, existing test suites and browser behaviour before and after each upgrade. Publish baseline results by framework, including successful, failed and unsupported cases. |
| 4. Resolve compatibility issues | Weeks 5–6 · 60 hours | Reproduce failures and fix dependency conflicts, configuration changes, complex imports and shared modules. Improve AST transformations and AI-assisted rules. Add a regression test for each fix and verify it on a fresh example. |
| 5. Verify migration coverage | Weeks 7–9 · 90 hours | Replace any project used to develop a fix with an unseen application. Repeat behaviour, rollback, recovery and repeat-run checks. Report coverage per framework and overall. Require at least 90% verified coverage overall and zero known critical regressions. |
| 6. Decide on v1.0.0 | Week 10 · 30 hours | Run the full regression suite and [release checks](#phase-6-release-decision-and-blockers). Verify security, performance, clean installation, documentation, supported versions, GitHub Actions and distribution packages. Publish v1.0.0 only if every requirement passes. Otherwise publish the remaining blockers. |

**How to score coverage.** Divide verified migrations by all eligible cases, including failed and unsupported cases in the denominator. Count a migration only after the application passes its checks. Source previews alone do not qualify.

| Measure | Current evidence | Release target |
| --- | --- | --- |
| Independent applications validated | 0 | 40, ten per framework |
| Distinct repositories in the release check | 32 development repositories | At least 72, including the 40 independent repositories |
| Verified migration coverage | Unknown | At least 90% overall |
| Frameworks with isolated upgrade tests | 4, with controlled offline examples | 4 within documented workflows |
| Frameworks with controlled end-to-end tests | 4 | 4, with independent application evidence |
| Known critical regressions | Independent review pending | 0 |
| Package version | 0.4.0 | 1.0.0 after approval |

### Release completion Phase 1 progress

The [selection report](tests/release/selection.json) covers the original 40 candidates and [36 replacements](tests/release/replacement-pins.json) pinned by commit and archive checksum. Of the original 12 with basic npm prerequisites, only Recharts cleared the additional metadata checks. Library and application suitability still need review. Across both lists, 28 lack prerequisites, 12 have incompatible metadata and 36 need further review. The latter group contains 18 Angular and 18 React projects. Vue and Preact still need suitable replacements.

The [nine baseline trials](tests/release/baseline-trials.json) produced five successful builds. The other four encountered a remote font request, a CSS budget violation or inconsistent dependency locks. Three successful builds have provisional case IDs and expected outcomes recorded before migration. Two are build controls without the targeted source patterns. No project has been promoted into the independent release pool. Original tests, browser baselines, project independence and eligibility still need verification. The current source scanner checks React test imports and cannot score root mount changes yet.

From a trusted checkout with development dependencies and Linux Docker containers, reproduce the metadata screen and individual trials with these commands.

```sh
python -m tests.release.selection
python -m tests.release.baseline_trial Pavith19/Simple_Calculator
python -m tests.release.baseline_trial manthanank/todo-app-angular-supabase
python -m pytest tests/test_selection.py tests/test_corpus_validation.py -q
```

The trial runner accepts pinned Angular and React samples with standard build scripts. It sends package metadata to a networked Docker build for npm installation with lifecycle scripts disabled. It then supplies the remaining source files to an offline disposable container and checks for built HTML. This verifies the original build only. No migration runs, and generated output stays inside Docker.

## Final production readiness roadmap

*Historical 12-week plan. The [release completion roadmap](#release-completion-roadmap) above covers the remaining work.*

**v1.0 remains blocked.** The [release check](tests/release/readiness.json) covers 32 development repositories. Of 689 matching files, 350 produced previews and 339 need review. Verified migration coverage is still unknown. The current package version is 0.4.0.

Plan for **12 weeks (360 hours)** at 30 hours per week for one developer. Allow another 4–8 weeks for major compatibility issues. The release decision depends on the evidence below.

| Phase | Timeline | Work and completion criteria |
| --- | --- | --- |
| 1. Independent real-world validation | Weeks 1–2 · 60 hours | Reserve 40 unseen open-source projects, ten each for Angular, React, Vue and Preact. Pin source revisions and checksums, exclude prior development projects, define eligible cases and record baseline results by framework. Track incorrect edits, misses, failures and cases awaiting verification. |
| 2. Improve migration coverage | Weeks 3–5 · 90 hours | Classify the 344 development files awaiting review. Expand AST rules and automatic rule generation for complex imports, dependencies and project layouts. Add negative tests for unnecessary changes. Target at least 90% verified coverage of eligible cases. |
| 3. Complete cross-framework migration | Weeks 6–7 · 60 hours | Complete Preact upgrades and improve Angular, React and Vue. Coordinate dependency, configuration and lockfile changes across modules and shared libraries. Demonstrate working builds before and after migration for all four frameworks. |
| 4. Verify application behaviour | Weeks 8–9 · 60 hours | Run existing test suites and compare rendering, navigation, forms and API interactions. Investigate visual changes and runtime errors. Inject failures and verify recovery, rollback, replay and unchanged inputs on independent applications. |
| 5. Strengthen security and reliability | Weeks 10–11 · 60 hours | Isolate all supported migration workflows for untrusted projects. Restrict commands and AI operations, test crash recovery and improve diagnostics. Compare initial and incremental runtime and peak memory at 50,000 and 100,000 files. |
| 6. Validate and release v1.0 | Week 12 · 30 hours | Rerun regression and independent checks across at least 72 distinct repositories overall. Verify clean installation, documentation, GitHub Actions and distribution packages. Require all preceding checks and zero known critical regressions. Publish v1.0.0 only on success. Otherwise publish the outstanding blockers. |

Freeze eligibility and expected outcomes before scoring. Divide verified migrations by all eligible cases, including unsupported cases and failures in the denominator. Report previews separately. Use development examples for tuning and replace any independent project used to design a fix before scoring the release.

### Phase 1 candidate review

The [candidate inventory](tests/release/release-candidates.json) contains ten tagged archives per framework. Initial screening found a framework dependency in a package manifest and a license file. These are leads, including libraries and tools. They do not count as verified applications. Run `python -m pytest tests/test_corpus_validation.py` to check the inventory and release gate offline.

1. Check the license, repository history, aliases and forks against prior development sources. Identify a runnable application or example, its locked framework version and the intended upgrade path. Record exclusions and replace unsuitable candidates before examining migration output.
2. Freeze the revision, application path, affected source locations, expected results, unchanged controls and baseline build, test and browser checks. Count each independently specified migration once. Keep unsupported eligible cases in the denominator. Report missing baselines separately.
3. Copy approved pins to [release-holdout.json](tests/release/release-holdout.json) with `held_out` set to true. Run `python -m tests.release.validation --production` for source previews. Record application outcomes separately and keep unverified previews out of the verified total. Report coverage as unknown when eligibility has yet to be established.

### Phase 2 development coverage

The [development replay](tests/release/coverage-replay.json) classifies all 344 files from the [frozen review baseline](tests/release/coverage-baseline.json). Reforge can now preview moving a single named `act` import from `react-dom/test-utils` to `react` alongside an existing default or named React import. It preserves aliases and leaves both import declarations in place. Conflicting local names, existing imports of `act` from React and ambiguous loaders stay in review.

Five more files produced previews across Material UI, React Component Util and Mantine. All 345 original previews stayed byte-for-byte identical. The replay produced 350 previews, passed 47 exact-output checks and made zero repeat edits. The remaining 339 files include 91 archived pages and 109 unconfirmed text matches. These results do not measure verified application migration coverage.

Run `python -m tests.release.coverage_replay` with the compiler fixture installed to reproduce the comparison. Use `--cache DIRECTORY` for previously downloaded archives. The command reads the 32 development repositories only. Keep the independent candidate pool separate.

### Phase 3 cross-framework upgrades

Reforge now exercises [Preact](tests/release/examples/preact-report.json) and [Vue shared modules](tests/release/examples/vue-shared-report.json) with npm and Chrome. Before installing the target framework, Reforge removes the legacy compatibility dependency from the staged project with scripts disabled for that removal. Strict peer dependency checks stay enabled. The checks compare browser output, inject a failing test, resume from the source version, roll back and replay the upgrade.

For trusted, single-package npm apps matching the [tested versions](#cross-framework-validation), preview changes with these commands. Remove `--dry-run` to build and test in a separate output directory. Project scripts run on the host.

```sh
automigrate upgrade ./preact-app --framework preact --project-wide --target 10 --output ./preact-out --dry-run
automigrate upgrade ./vue-app --framework vue --project-wide --target 3 --output ./vue-out --dry-run
```

These controlled examples leave the independent release requirements in place. Unsupported exports, custom plugin setup and unresolved dependencies still require review.

### Phase 4 browser and API verification

Use `--browser-check` with a trusted app and a static `dist/index.html` build as described in the [browser setup](#production-phase-3-browser-verification). The following plan enters a synthetic item, submits the form and waits for confirmation.

```json
{
  "ready": "form",
  "api": [
    {
      "method": "POST",
      "path": "/api/items",
      "body": {"name": "Apples"},
      "status": 201,
      "response": {"message": "Saved Apples"}
    }
  ],
  "steps": [
    {"action": "fill", "selector": "input", "value": "Apples"},
    {"action": "click", "selector": "button"},
    {"action": "wait", "selector": "output", "expect_text": "Saved Apples"}
  ]
}
```

With a nonempty `api` list, Chrome intercepts same-origin fetch and XMLHttpRequest calls in order. Each request must match the method, path including query string and optional JSON object body. The browser receives the supplied JSON response offline. Missing, extra or mismatched requests fail verification. Use up to 50 exchanges of 64 KiB each. The `expect_text` field checks exact visible text on a wait step. Use synthetic data and keep credentials out of plans.

The [React form report](tests/release/examples/react-api-report.json) covers rendering, form state, a POST request, confirmation and hash navigation. An injected wrong payload blocked React 19 after the build and app tests passed. React 18 stayed active. A clean retry, rollback and replay matched all four browser snapshots. Run `python tests/release/plugin_paths.py --case react-api` with npm, Chrome and the compiler fixture to reproduce. This controlled check uses a simulated API. Independent application tests and live backend behaviour remain unverified.

### Phase 5 isolation, recovery and scale

Build the [upgrade image](docker/upgrade.Dockerfile) from a trusted Reforge checkout with Docker Desktop set to Linux containers. Building needs network access. Rebuild after changing Reforge or its approved dependency list. Run the CLI outside the downloaded project.

```sh
docker build -f docker/upgrade.Dockerfile -t reforge-upgrade:local .
automigrate upgrade-isolated ./download --framework preact --target 10
```

This command rehearses a project-wide upgrade, including baseline and target installs, builds and tests, in one disposable container. Supported targets are React 18 or 19, Vue 3 and Preact 10 using the pinned project-wide paths. It requires a package lock, the [supported Node scripts and file types](#production-phase-5-isolation-and-scale) and a complete offline npm cache. Lifecycle hooks are disabled. The container has no network or host mounts and runs as a non-root user with one CPU, 2 GiB of memory and a ten-minute timeout. Missing dependencies stop the run. The host receives the exit status and the last 8 KiB of logs. The migrated copy is discarded. Treat script output as untrusted and keep secrets out of the input.

### Release completion Phase 2 Angular isolation

Build the base image above first, then build the [Angular image](docker/angular.Dockerfile) from the same checkout.

```sh
docker build -f docker/angular.Dockerfile -t reforge-angular:local .
automigrate upgrade-isolated ./download --framework angular --target 20 --retry-once
```

The [Docker test](tests/test_isolated_checks.py) upgraded a small standalone application from Angular 16 through 20. It compiled with ngc and ran tests at each stage using Node 18.20.8 through Angular 17 and Node 22.18.0 thereafter. An injected test failure at 17 resumed from 16 in a fresh copy. Host files were unchanged. React 16→18 and 18→19, Vue 2→3 and Preact 8→10 also passed locally.

Use a single Angular CLI application with `angular.json`, `package-lock.json` and the same restricted Node scripts described above. Choose a target from 17 through 20. Angular gets 5 GiB and ten minutes for the entire run. The optional retry applies once to a failed build or test after a validated stage, within the same container. Closing the container discards all checkpoints. Only the [seeded npm packages](docker/angular_cache.py) are available offline. Additional libraries and typical `ng build` or `ng test` scripts require separate support.

Browser plans, model suggestions and arbitrary npm scripts remain outside this isolated path. The ordinary `upgrade` command still requires trusted projects. After an interruption, inspect `progress.json` in the output directory for the last attempted stage. Use `--resume` with the original settings to retry from the last validated checkpoint in a fresh copy. Missing, linked or corrupt history requires investigation or a new output directory.

Run `python -m tests.release.scale_check --large` with development dependencies and the compiler fixture installed. These Linux container measurements used two CPUs, a 5 GiB memory limit and a memory-backed temporary directory. Each generated TypeScript project consists of independent 100-file chains. Times exclude project creation. Peak memory estimates sum worker and child RSS sampled every 50 ms.

| Files | First scan | Unchanged | One value edited |
| --- | --- | --- | --- |
| [50,000](tests/release/scale-check-50000.json) | 14.19 s / 926 MiB | 5.61 s / 480 MiB | 8.83 s / 937 MiB |
| [100,000](tests/release/scale-check-100000.json) | 28.25 s / 1,525 MiB | 11.52 s / 932 MiB | 17.50 s / 1,622 MiB |

Both projects had zero unresolved references and identical graph hashes across the three runs. Editing one value re-resolved only 100 files, although peak memory still exceeded the initial scan. These are analysis measurements. The isolated upgrade input limit remains 25,000 files.

### Phase 6 release decision and blockers

The [candidate audit](tests/release/candidate-audit.json) verified all 40 archive checksums without running project code. Twelve repositories contained a non-workspace package with a direct framework dependency, build and test scripts and an npm lockfile in the same directory. This is a prerequisite check only. Review those packages for compatible locked versions, runnable applications and independence. The other 28 need a different application path or replacement.

| Release requirement | Evidence | Remaining work |
| --- | --- | --- |
| 72 distinct release repositories | 32 development repositories and zero approved independent projects | Approve ten independent projects per framework and reproduce their baseline builds. |
| At least 90% verified migration coverage | Unknown | Freeze eligible cases, then verify upgrades, browser behaviour and rollback. Include missed cases. |
| Isolated upgrades | Controlled offline checks for all four frameworks | Verify the selected applications fit the offline cache and script restrictions. |
| No critical regressions | Controlled samples only | Review failures and require zero critical regressions for every independent application. |

Run `python -m tests.release.candidate_audit` to refresh the screening results. Before scoring, commit a JSON object mapping stable case IDs to source paths in `tests/release/eligibility/<archive-sha256>.json` for each approved archive. Record expected outcomes during review. Add the SHA-256 of that file as `eligibility_sha256` and the list of passing IDs as `verified_cases` to the [application evidence](#phase-6-real-world-release-validation). Missing evidence, changed plans, duplicate IDs and claims for unchanged files prevent a verified score.

Run `python -m tests.release.validation --require-release` to refresh the release decision. A blocked result exits with code 1. The [installation and packaging instructions](#production-phase-6-release-decision) explain how to check the distribution before staging a release.

## Production readiness roadmap

**Estimated effort is 16 weeks (480 hours) for one developer working 30 hours per week.** Major compatibility issues or an expanded framework scope could extend the work to five or six months. The plan prioritises Angular, React, Vue and Preact before adding more frameworks.

**Release status remains blocked.** The [real-world benchmark](#phase-6-real-world-release-validation) scanned 16,995 files across 21 projects. Only Angular produced changes on previously unseen projects in that benchmark. The [Phase 3 checks](#production-phase-3-browser-verification) cover ten React examples from one collection. Independent application evidence across all supported frameworks is still missing.

| Phase | Timeline | Work | Completion check |
| --- | --- | --- | --- |
| 1. Improve migration coverage | Weeks 1–3 · 90 hours | Classify the 323 files awaiting review. Group recurring patterns, extend AST rules across all four frameworks and add tests for code that should stay unchanged. | Target 75–85% of eligible migration cases. Report missed cases, incorrect edits and unnecessary changes by framework. |
| 2. Migrate complete applications | Weeks 4–6 · 90 hours | Coordinate source, configuration, dependency and lockfile updates. Resolve compatibility issues across shared modules and multiple entry points. | Migrate at least 10 complete open-source applications and reproduce successful builds before and after each upgrade. |
| 3. Verify application behaviour | Weeks 7–9 · 90 hours | Automate builds, existing tests and browser comparisons. Exercise rendering, navigation, forms and interactions. Capture runtime errors and visual differences. | Compare each migrated app with its baseline. Investigate differences, inject failures and verify automatic rollback restores the last working version. |
| 4. Expand AI-assisted rule generation | Weeks 10–12 · 90 hours | Use official guidance and real examples to propose rules for unsupported patterns. Validate candidates on unseen projects, score confidence, save reusable rules and route uncertain cases to review. | Target 85–90% of eligible cases across the supported frameworks. Demonstrate safe refusal of ambiguous cases. |
| 5. Improve security, performance and scalability | Weeks 13–14 · 60 hours | Isolate downloaded projects before running scripts. Restrict commands and rule operations. Add incremental analysis and caching, improve error logs and measure memory use. | Process a single project with at least 10,000 files. Compare runtime and peak memory on initial and repeat runs, and verify unsafe operations are blocked. |
| 6. Validate and release v1.0 | Weeks 15–16 · 60 hours | Run end-to-end regression tests across supported versions. Improve CLI errors, verify installation instructions, automate packaging and deployment, and publish a readiness report. | Test 30 or more projects overall. Publish v1.0 only if all release checks pass and no known critical regressions remain. Otherwise publish the remaining blockers. |

### Measuring production readiness

Define eligible migration cases and reserve unseen projects before extending the rules. Calculate coverage as verified migrations divided by all eligible cases, including unsupported cases as misses. Report unresolved cases separately. Keep source previews, successful builds, behaviour checks and rollback results separate so a file edit alone never counts as a verified application migration.

Use trusted applications or isolated environments for early build and browser tests. Before release, run `python -m tests.release.validation --require-release` and review the [production readiness report](tests/release/readiness.json) alongside the application, security and performance results.

### Production Phase 1 progress

The [original review queue](tests/release/review-baseline.json) records all 323 files skipped by the earlier benchmark. The [Phase 1 replay](tests/release/production-coverage.json) groups them by reason and shows which now produce a preview. Of the original files, 91 are archived release pages and 105 are text matches where the parser found no verified edit. These remain visible in the counts pending eligibility review.

| Framework | Original previews | Files reviewed | New previews | Still unresolved |
| --- | ---: | ---: | ---: | ---: |
| Angular | 314 | 234 | 6 | 228 |
| React | 3 | 78 | 8 | 70 |
| Vue | 9 | 4 | 0 | 4 |
| Preact | 1 | 7 | 0 | 7 |
| **Total** | **327** | **323** | **14** | **309** |

The conditional preview now handles Angular void elements such as checkbox inputs. A verified named import can move alongside an existing namespace import. Preact also supports calls through literal property names such as `compat['createElement']`. Dynamic keys, unknown exports and conflicting bindings still require review.

The replay produced **341 previews from 650 matching files**. The original 327 outputs were identical and a second pass proposed no further edits. The new previews came from Angular components, Angular and React Router. These projects now inform rule development. Reserve fresh projects for independent validation before claiming the 75–85% target. The [historical benchmark](#phase-6-real-world-release-validation) below preserves the earlier results.

Run `python -m tests.release.production_coverage` to replay the pinned sources. Pass `--cache DIRECTORY` to reuse downloaded archives. Run `python -m pytest tests/test_production_coverage.py` with `REFORGE_BROWSER_TESTS=1` for the Angular checkbox interaction check and `python -m tests.release.import_forms` for nine controlled browser examples. These checks do not establish application-level behaviour for the 14 new previews.

### Production Phase 2 application builds

The [application build report](tests/release/application-builds.json) covers **10 distinct React example apps from one [open-source collection](https://github.com/john-smilga/react-projects/tree/181d6adf89c8c61c72a0b8c5c1a8ad6af15e6d19)**. All ten built on React 16.14.0 and again after Reforge migrated them to 18.3.1. The changes covered the entry file, JSX configuration, package manifest and lockfile. Each run checked the original files for changes and compared the planned edits with the staged results.

Run `python -m tests.release.application_builds` with the Angular compiler fixture installed, npm and network access. The runner verifies the archive checksum, copies the apps' source and public assets into temporary directories, and supplies a controlled npm manifest, TypeScript configuration and esbuild 0.25.10. It checks the compiled JavaScript, CSS and HTML links. It does not run the original Create React App scripts, upstream tests or downloaded bundles. Phase 3 runs a separate browser comparison.

For a trusted single npm app with React and React DOM locked at 16.14.0, preview a two-entry upgrade with the following command.

```sh
automigrate upgrade ./app --framework react --target 18 --project-wide --entry src/main.jsx --entry src/admin.jsx --dry-run
```

Review the plan, then replace `--dry-run` with `--output ./stages` to run the app's build and test scripts in staged copies. Repeat every `--entry` on resume or rollback. Entries must be distinct project-relative files. Without explicit entries, the planner expects one conventional main or index file. The planner checks for common omitted mounts and missing local assets. List every mount explicitly when there are several.

The separate [two-entry Chrome test](tests/release/project-wide.json) covers React 18.3.1 to 19.2.4 with a shared service and circular imports. It checks both rendered roots and exercises failure, resume, rollback and replay. Run `python tests/release/plugin_paths.py --case project-wide` to reproduce it. The two React upgrade paths each require legacy mounts. The output of the first path already uses `createRoot`, so the second path cannot be chained automatically.

### Production Phase 3 browser verification

Use `--browser-check` on a trusted app whose build produces a static `dist/index.html`. Install Chrome and run `npm ci --prefix fixtures/angular-baseline --ignore-scripts` for Playwright. The upgrade runs the build and test scripts first, then opens the built page in a fresh offline browser context. The scripts themselves still run with your account permissions.

Save a plan such as `flow.json` with selectors that match your app. Use synthetic input values.

```json
{
  "ready": ".grocery-form",
  "width": 480,
  "steps": [
    {"action": "fill", "selector": ".grocery", "value": "Apples"},
    {"action": "click", "selector": ".submit-btn"},
    {"action": "wait", "selector": ".grocery-item"},
    {"action": "click", "selector": ".clear-btn"}
  ]
}
```

```sh
automigrate upgrade ./app --framework react --project-wide --target 18 --browser-check ./flow.json --output ./checked-stages
```

Use 1–25 steps with `click`, `fill`, `hover` or `wait` for a visible element. Each step captures the URL path, query and fragment, page title, visible text, form state, links and a viewport screenshot. Reforge stores hashes in `upgrade.json` and checks each target against the original baseline, including the initial render. It disables animation and uses software rendering. A runtime error, console error, failed action, changed Chrome version or hash mismatch prevents promotion. The last validated stage stays active. Inspect `failure.json` and the failed copy. Repeat the same command with `--resume` to retry. Changing the plan requires a fresh output directory.

**Results.** All ten React 16.14.0 → 18.3.1 production builds matched across 22 actions and 32 states in the [browser report](tests/release/application-behaviour.json). The flows covered navigation menus, forms, filtering, sliders, an accordion and a modal. Each deliberate visual failure left the React 16 checkpoint active. All ten clean retries passed. Reproduce with `python -m tests.release.application_behaviour` or run the manual GitHub validation workflow.

**Limits.** These are controlled production builds at 480 × 800. The runner uses `placeholder_assets` to replace remote images and stylesheets with placeholders. The CLI rejects remote resources by default. Exact screenshots can vary with rendering or timing. Development builds exposed an unknown DOM property warning in the accordion example, which remains unresolved. These checks cover the recorded flows only.

### Production Phase 4 AI-assisted import rules

The `named` pattern looks for value imports that the standard planner sent to review. It uses the [installed version checks](#phase-3-javascript-and-typescript-import-previews) and a small set of documented APIs.

| Framework | Additional preview | Evidence |
| --- | --- | --- |
| React | Move `act` from `react-dom/test-utils` while preserving an existing default React import. | [React guidance](https://react.dev/warnings/react-dom-test-utils) and [React Hooks Testing Library](https://github.com/testing-library/react-hooks-testing-library/blob/v8.0.1/src/dom/pure.ts) |
| Vue | Move `defineComponent` and `nextTick` from `@vue/composition-api` to `vue`. | [Vue API](https://vuejs.org/api/general.html) and [composition API tests](https://github.com/vuejs/composition-api/blob/v1.7.2/test/setup.spec.js) |
| Preact | Move `cloneElement` from `preact-compat` to `preact/compat`. | [Preact upgrade guide](https://preactjs.com/guide/v10/upgrade-guide/) and [compatibility tests](https://github.com/preactjs/preact-compat/blob/3.19.0/test/index.js) |

```sh
automigrate rules discover-imports --pattern named --framework vue --project ./app --model qwen2.5-coder:3b --save ./vue-candidate.json
automigrate rules discover-imports --pattern named --framework vue --project ./another-app --candidate ./vue-candidate.json
```

Use an installed local Ollama model and save to a new file outside the project. The model sees version information, verified symbol names and bundled guidance with example summaries. It selects symbols or requests review. Reforge supplies the destination and guards, tests aliases and unsafe cases, then verifies that only the module path changes. Unknown exports, binding conflicts, plugin setup and type-only imports stay in review. Replay checks the candidate contents and scope without contacting the model. All candidates remain inactive and require human review.

The evidence score awards one point for verified scope, one for passing isolated checks and one for matching at least two files with different contents. Only previews passing the first two checks receive a score. A score of 3/3 does not establish application correctness.

The [local model report](tests/release/named-discovery.json) separates three development projects from nine additional projects withheld from candidate generation. Of 12 additional source previews, eight were Vue and four were React. Two React previews came from the withheld group. Neither Preact archive had a matching import. Three controlled examples passed offline Chrome checks. The upstream files were inspected against pinned package metadata without building their applications. The 85–90% target remains unverified.

Run `python -m tests.release.named_discovery` with Chrome, the Angular compiler fixture, npm, network access and local Qwen installed. Run `python -m pytest tests/test_named_discovery.py` to check the saved evidence and refusal paths offline. React still defaults to the [declaration workflow](#phase-5-ai-assisted-discovery-for-skipped-imports) when the pattern is omitted. Angular uses its existing template rule generator.

### Production Phase 5 isolation and scale

Use the following commands from a trusted working directory to check a downloaded, self-contained Node project. Docker must support Linux containers.

```sh
docker pull node@sha256:752ea8a2f758c34002a0461bd9f1cee4f9a3c36d48494586f60ffce1fc708e0e
automigrate verify-isolated ./download
automigrate verify-isolated ./download --test-only
```

The default runs the package's build and test scripts. Supported commands are `node FILE.js`, `node --test` and `node --test FILE.js`, including .cjs and .mjs files. Reforge copies selected source files into a disposable offline container with no host mounts. It skips hidden files, dependencies and build directories. Keep secrets out of the source tree, as scripts can print file contents. There is no dependency installation or host fallback. Limits include 25,000 input files, 128 MiB of input, 512 MiB of container memory, one CPU and 120 seconds. Results include the exit code and the last 8 KiB of output.

The MCP test tool uses isolation by default. Only set `REFORGE_TRUSTED_MCP_TESTS=1` on a server with trusted callers and projects to enable host test commands. Ordinary migration and upgrade commands that run project scripts still require trusted projects. Reforge also checks rule operations again before execution.

The [Windows benchmark](tests/release/scale-check.json) used a generated TypeScript project with 100 independent chains of 100 files. All three scans produced the same 19,800 graph edges with zero unresolved references.

| Scan | Time | Sampled peak memory | Files reused from cache | Files re-resolved |
| --- | ---: | ---: | ---: | ---: |
| First | 88.23 s | 317.7 MiB | 0 | 10,000 |
| Unchanged | 6.17 s | 150.8 MiB | 10,000 | 0 |
| One value edited | 10.31 s | 326.1 MiB | 9,999 | 100 |

Run `python -m tests.release.scale_check` with the development dependencies and Angular compiler fixture installed to regenerate the report. Memory is the sum of worker and child process RSS sampled every 50 ms. It can count shared pages twice or miss short peaks. The one-file edit used slightly more peak memory than the first scan.

### Production Phase 6 release decision

**v1.0 remains blocked.** The [production scan](tests/release/readiness.json) checked 29,032 source files across 32 distinct repositories. Of 689 matching files, 350 produced previews and 339 need review. All 47 independently specified output checks passed. A second pass produced zero additional edits. These counts measure source previews. The ten React browser examples come from one collection and do not establish application coverage across frameworks.

The historical 21 repositories and 11 additional discovery repositories have informed development. Reserve fresh projects for Angular, React, Vue and Preact in [release-holdout.json](tests/release/release-holdout.json) using the [pin format](tests/release/validation-pins.json) with `held_out` set to true. Each framework needs an independent change with [application evidence](#phase-6-real-world-release-validation). Review eligible-case coverage and critical regressions before approving any release.

From a fresh checkout with Python 3.11 and Node 22.18.0, run the following commands in a virtual environment.

```sh
python -m pip install ".[dev]"
npm ci --prefix fixtures/angular-baseline --ignore-scripts
automigrate --version
automigrate list-frameworks
python -m pytest -q
python -m build
python -m tests.release.validation --require-release
```

For a wheel installed outside the checkout, set `REFORGE_ANGULAR_ROOT` to the absolute path of the installed `fixtures/angular-baseline` directory. The final command downloads checksum-pinned source archives, writes the report and exits with an error while blockers remain. Use `--production` alone to refresh the report without requiring release approval.

The Upgrade validation workflow builds the source archive and wheel and tests installation outside the checkout. Manual runs require regression, browser, isolation and package checks before the production scan. The workflow retains the readiness report even when the scan reports blockers. Test distributions are for evaluation only.

The optional `stage_release` input only runs for an existing `v1.0.0` tag after all checks pass. It attaches matching 1.0.0 packages and the report to a GitHub draft for maintainer review. Public release remains manual.

## Increasing real-world migration coverage

**16 weeks · 480 hours at 30 hours per week.** The [initial source scan](tests/release/upstream-results.json) examined 1,216 files across four projects. Learned rules changed two of the 131 files containing target syntax. Some files contain multiple migration opportunities and some may need no changes. Eligible coverage is still unmeasured.

| Phase | Timeline | Work | Completion check |
| --- | --- | --- | --- |
| 1. Real-world analysis and benchmarking | Weeks 1–2 · 60 hours | Revisit all 131 files, classify skips, separate irrelevant hits from unsupported migrations and expand the pinned open-source sample. | Publish framework baselines with a reason and reproducible test for each skip. |
| 2. Advanced Angular templates | Weeks 3–5 · 90 hours | Handle multiple directives, nested conditions and loops, aliases, else branches and template references in inline and external templates. Preserve variable scope. | Target 60–75% of eligible Angular cases with successful compilation and browser checks. |
| 3. JavaScript and TypeScript migrations | Weeks 6–8 · 90 hours | Support mixed, default, named and namespace imports, CommonJS, destructuring, dynamic imports and aliases. Verify replacement APIs and prevent binding conflicts or duplicate dependencies. | Target 70–85% of eligible import cases with passing behaviour checks. |
| 4. Project-wide dependency migration | Weeks 9–11 · 90 hours | Trace components, services, shared modules, barrels, re-exports and cycles. Coordinate code, configuration and dependency updates. | Demonstrate passing builds and tests, then inject a failure and verify complete rollback. |
| 5. AI-powered rule discovery | Weeks 12–14 · 90 hours | Cluster unsupported patterns, retrieve official guidance and real examples, propose rules with an LLM and validate them in isolation. Store reusable candidates and route uncertain cases to review. | Show recovery on unseen cases and safe refusal on ambiguous ones. Target 80–90% of supported patterns. |
| 6. Production validation and release | Weeks 15–16 · 60 hours | Expand to at least 20 open-source projects and 10,000 files. Run builds, regression, integration and browser tests. Measure accuracy, coverage, runtime, repeat edits and rollback reliability. | Publish per-framework reports and release notes. Require held-out targets and no known critical regressions for a release candidate. |

These percentages are engineering targets. Define eligibility before testing, count unsupported eligible cases as misses and report unresolved cases separately. Measure verified migrations against eligible opportunities. Track incorrect edits and changes to unrelated code separately. Reserve held-out projects for validation and keep the small controlled benchmarks as regression checks.

### Phase 1 real-world baseline

The [file-level report](tests/release/real-world.json) keeps the original 131 matches separate from new samples. Each entry records the file, decision, reason and whether a source edit occurred. For parsed sites it also lists line numbers and syntax details.

| Original sample | Changed | Unsupported | Excluded | Main finding |
| --- | ---: | ---: | ---: | --- |
| Angular | 0 | 23 | 91 | The active templates have multiple roots, nested conditions or hosts outside the learned scope. |
| React | 2 | 0 | 0 | Both source diffs move the act import. |
| Vue | 0 | 11 | 0 | Mixed imports and names outside the training examples need review. |
| Preact | 0 | 4 | 0 | The references use CommonJS require. |

The baseline excludes ng-bootstrap's `demo/src/public/releases/` subtree as archived demo material. The remaining 40 files are candidates pending eligibility and behaviour checks. A file can contain several sites. No verified application coverage percentage follows from these counts.

The expansion adds [React Testing Library v13.4.0](https://github.com/testing-library/react-testing-library/tree/v13.4.0). Its 27 scanned files yielded one unsupported namespace import and one declaration file for review. This brings the sample to 1,243 files across five projects.

Run `python -m tests.release.real_world --check` to verify the saved decisions against checksum-pinned sources. Omit `--check` to refresh the report. Run `python -m pytest tests/test_real_world.py` for offline regression checks with the Angular baseline dependencies installed.

### Phase 2 Angular template migration

An approved conditional rule can now preview multiple matches across sibling elements, nested templates and static inline component templates. A rule trained on one host stays limited to that tag. Training on different hosts allows the existing wildcard selector. Plain and alias rules remain separate. Shared external templates, dynamic inline values and unsafe fallbacks require review.

```sh
automigrate rules preview wrap --version 1 --project ./app
automigrate rules apply wrap --version 1 --project ./app --template-plan PLAN_FROM_PREVIEW
automigrate rollback ./app --run-dir RUN_DIR_FROM_APPLY
```

Use the ID and version of an approved Angular 20.3.0 rule. Review the diffs, site counts, affected components and skipped files before passing the returned plan digest. The command checks the plan again, replays each scoped edit and runs project validation. Failed checks restore the batch. Omitting the digest keeps the original single-host application path.

The learned pass leaves loops and other selectors intact. The built-in control-flow migrator handles nested loops and can inline a single-use sibling fallback with simple property interpolation. Async conditions and shared or unresolved references still require review.

**Source-level results.** A wildcard rule learned from two bundled examples changed 52 of 59 conditional sites across 21 of the 23 non-archived ng-bootstrap templates. All changed templates reparsed and a second pass made no edits. The [site report](tests/release/angular-sites.json) lists the two blocked templates and the separate controlled browser check. Run `python -m tests.release.angular_sites` to reproduce with the Angular baseline installed and Chrome available.

The controlled fixture compiled and matched before and after toggling visibility through three states. It exercises nested conditions, a loop, an alias and an interpolated fallback.

**Component validation.** The [offline browser run](tests/release/angular-demos.json) covered 15 of the 23 non-archived templates (65.2%). These were the standalone demos with no relative TypeScript imports. All 15 compiled before and after the rewrite and matched on initial text, element structure and form state. Three also passed interaction checks for closing toasts and clearing a rating. Six additional rewritten templates only passed source checks. Two files stayed unchanged.

Run `python -m tests.release.angular_demos` to repeat the comparison. It downloads the checksum-pinned ng-bootstrap 15.1.2 examples, builds both versions with Angular 20.3.0 and ng-bootstrap 19.0.1, then runs Chrome offline with placeholder images. Both builds use strict Angular templates. The older demo classes need TypeScript's strict property initialization and strict function types disabled. Unused NgIf imports can produce compiler warnings. This measures component rendering and selected interactions, not complete application behaviour or coverage of all eligible directives.

### Phase 3 JavaScript and TypeScript import previews

Run `automigrate rules preview-imports --framework vue --project ./app` to inspect suggested diffs and review reasons. Choose `react`, `vue` or `preact`. This read-only command checks the installed source versions below. It uses a built-in list of verified exports, independent of learned rule approvals. It does not install dependencies, change source files or apply a project upgrade.

| Source packages | Target | Source previews / matches |
| --- | --- | ---: |
| React and React DOM 18.3.1 | React 19.2.4 | 3/4 |
| Vue 2.6.14 and @vue/composition-api 1.7.2 | Vue 3.5.22 | 9/11 |
| Preact 8.5.3 and preact-compat 3.19.0 | preact/compat 10.26.4 | 1/4 |

The planner follows named imports, aliases, namespace members, Preact default and mixed imports, CommonJS property reads, destructuring and awaited literal imports. It can mark Vue `Ref` as a type and merge `Vue.nextTick` calls into a named Vue import when that is the default binding's only use. Unknown exports, shadowed loaders, ambiguous bindings and unsafe merges need review.

The [source report](tests/release/import-forms.json) records 13 previews across 19 matches in four pinned archives. Six files remain for review, including two Vue plugin setups, a React declaration file, two removed Preact APIs and one legacy element representation. The replay tests source text against expected edits without running those projects or assuming their installed dependency versions.

Run `python -m tests.release.import_forms` to refresh the report. The runner checks package exports, type-checks a controlled Vue example and compares nine isolated examples before and after migration in offline Chrome. The upstream applications were not built or run, so verified application coverage remains unmeasured.

### Phase 4 project-wide dependency migration

Use `--project-wide` for the three pinned transitions above. Start with a trusted single npm app with a lockfile and noninteractive build and test scripts. Install the analysis tools with `npm ci --prefix fixtures/angular-baseline`.

```sh
automigrate upgrade ./app --framework react --target 19 --project-wide --dry-run
automigrate upgrade ./app --framework react --target 19 --project-wide --output ./stages
```

The preview lists proposed diffs, affected source files and dependency cycles. The planner follows local imports and named re-exports through shared modules. Vue and Preact require at least one supported legacy module reference. React and Vue require a supported legacy mount in each selected entry. Use repeated `--entry` options for [multiple entries](#production-phase-2-application-builds). Wildcard exports from the legacy module, unresolved relative imports, dynamic module paths and unsupported plugin setup require review.

The second command runs npm and project scripts in separate copies. It updates imports, the mount where applicable, package versions and the lockfile. React can also switch a root JSON compiler configuration from classic JSX to `react-jsx`. Vue and Preact remove the old compatibility dependency. Use `--framework vue --target 3` or `--framework preact --target 10` for those paths.

Only stages that pass build and test enter `stages/upgrade.json`. After a failure, inspect `failure.json` and the failed copy. Repeat the second command with `--resume` to retry from the last verified stage or with `--rollback-to 18` to select the React 18 checkpoint. Earlier and failed copies remain available. The source stays unchanged. Use a new output directory if you edit the source.

The [React sample report](tests/release/project-wide.json) records a shared re-export, a service cycle, matching Chrome output, an injected React 19 test failure, recovery, rollback and replay. Run `python tests/release/plugin_paths.py --case project-wide` with npm and Chrome to reproduce. The test also checks the original source, configuration, manifest and lockfile against the restored checkpoint. See the [cross-framework checks](#cross-framework-validation) for Vue and Preact.

### Phase 5 AI-assisted discovery for skipped imports

`rules discover-imports` groups files by the reason the Phase 3 preview skipped them. It uses the same installed source versions for React, Vue and Preact. Run it without a model to inspect the groups. The first model-assisted pattern covers React declarations with a single named `act` import used only in `typeof` queries.

```sh
automigrate rules discover-imports --framework react --project ./app
automigrate rules discover-imports --framework react --project ./app --model qwen2.5-coder:3b --save ./act-candidate.json
automigrate rules discover-imports --framework react --project ./another-app --candidate ./act-candidate.json
```

The model receives a pattern summary, a count, versions and bundled evidence from [React's guidance](https://react.dev/warnings/react-dom-test-utils) and a [React Hooks Testing Library example](https://github.com/testing-library/react-hooks-testing-library/blob/v8.0.1/src/dom/pure.ts). No project source or file paths go to Ollama. The model selects a restricted operation. Reforge checks the proposal against a fixed scope, runs positive and negative parser checks, and verifies that only the module path changes. Uncertain cases stay in the review list.

Save to a new file outside the project. A successful preview creates an inactive candidate. Replay checks its evidence, versions, operation and guards again without calling a model. Neither command edits application files or enables automatic application.

The [local Qwen run](tests/release/discovery.json) recovered one previously skipped declaration from React Testing Library v13.4.0 and rejected a synthetic unsafe export. Separate TypeScript probes compiled against both React versions. Run `python -m tests.release.discovery qwen2.5-coder:3b` with the local model, Angular baseline tooling, npm and network access to repeat the check. The upstream project was not built. Other patterns still require review, and the 80–90% target remains unverified.

### Phase 6 real-world release validation

**Release candidate blocked.** The [source report](tests/release/validation.json) covers 21 [checksum-pinned projects](tests/release/validation-pins.json). Five appeared in earlier phases. The other 16 were held out for this run. Of the 327 proposed edits, 282 came from held-out Angular projects. None of the new React, Vue or Preact projects produced an edit.

| Framework | Projects | Files scanned | Matching files | Proposed changes | Needs review | Held-out changes | Exact output checks passed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Angular | 5 | 12,229 | 548 | 314 | 234 | 282 | 17/17 |
| React | 7 | 2,919 | 81 | 3 | 78 | 0 | 3/3 |
| Vue | 5 | 1,518 | 13 | 9 | 4 | 0 | 9/9 |
| Preact | 4 | 329 | 8 | 1 | 7 | 0 | 1/1 |
| **Total** | **21** | **16,995** | **650** | **327** | **323** | **282** | **30/30** |

The scanner reads files under 300,000 bytes. It checks Angular HTML and TypeScript for `*ngIf` and JS/TS variants for legacy package names in other frameworks. It includes tests, examples and archived files. It skips Vue single-file components. The matching count includes text that may need no migration. A proposed change may cover only part of a file. The 327/650 ratio measures how often the preview changed a matching file. Application migration coverage remains unknown.

The cached scan took 43.6 seconds. All 327 proposals were stable on a second pass. Independent expected text was available for 17 simple Angular templates and all 13 changed import files. The other 297 proposals lack an independent correctness check. The [controlled rules](tests/release/rule-coverage.json) and four saved rollback checks are reported separately. Preact has no recorded full rollback run.

Run `npm ci --prefix fixtures/angular-baseline --ignore-scripts` and `python -m tests.release.validation` to refresh the report. This downloads tagged archives, verifies SHA-256 and reads source in memory without executing upstream apps. Use `--cache DIRECTORY` for existing archives named `owner_repo.tgz`. The manual GitHub validation workflow also generates the report. Run `python -m pytest tests/test_corpus_validation.py` for offline checks.

Use `python -m tests.release.validation --require-release` to fail when release evidence is missing. Each framework needs a held-out change. Each changed held-out project needs a reviewed report in `tests/release/held-out/<archive-sha256>.json` matching the framework, output digest and changed files. The [evidence check](tests/release/validation.py) requires passing builds, tests, browser comparison, rollback and replay, unchanged input and zero critical regressions. No held-out application results have been supplied.

## Increasing automatic rule coverage from 50% to 100%

**12 weeks · 360 hours at 30 hours per week.** The [original benchmark](tests/release/learning-results.json) has four correct edits out of eight required changes and four unchanged controls. The gaps are an Angular conditional alias and grouped imports in React, Vue and Preact. The goal is eight correct edits, no incorrect edits and no changes to controls. Keep a separate expanding benchmark for real projects so new cases never change the original denominator.

| Phase | Timeline | Work and completion check |
| --- | --- | --- |
| 1. Coverage analysis and benchmarking | Week 1 · 30 hours | Reproduce 4/8, assign each miss a reason and a regression case, and add a separate set of real-world examples. Report coverage, accuracy and false positives by framework. |
| 2. Advanced AST pattern recognition | Weeks 2–3 · 60 hours | Recognise Angular conditional aliases, nested conditions, complex expressions and formatting variations. Verify variable scope and rendered behaviour. Target 5/8 (62.5%). |
| 3. Multi-import rule generation | Weeks 4–5 · 60 hours | Handle groups, aliases and mixed imports. Verify each export, split partial moves and prevent duplicate bindings or collisions. Target 6–8/8 (75–100%) and verify all three grouped cases. |
| 4. Complex and cross-file migrations | Weeks 6–8 · 90 hours | Trace shared components, dependencies and re-exports. Validate coordinated edits and test rollback of the entire change. Require 8/8 and passing cross-file checks. |
| 5. AI-assisted fallback and recovery | Weeks 9–10 · 60 hours | Propose rules for unseen patterns, retry with validation feedback within a fixed limit and save validated candidates. Send uncertain edits for review. Preserve 8/8 and test both recovery and refusal to edit. |
| 6. Real-world validation and release | Weeks 11–12 · 60 hours | Run builds, regression tests, browser comparisons and repeat migrations on larger open-source projects. Require 8/8, unchanged controls and no known regressions. Publish separate results per framework and update release notes. |

Coverage measures required cases attempted. Accuracy measures correct edits among attempts. A change to a control is a false positive. Reaching 100% coverage on eight cases alone does not establish correctness or general support for every application.

### Phase 1 coverage report

With the Angular baseline dependencies installed, run `python -m tests.release.rule_coverage` from the repository root. Review the [case-by-case report](tests/release/rule-coverage.json) before accepting any new snapshot. Run `python -m pytest tests/test_rule_coverage.py` to compare current output against the saved results. These checks use local parsers and measure exact source edits. Browser validation runs separately.

Both sets started at 4/8 with four unchanged controls each. The expanded set uses small examples adapted from the catalog and baseline templates plus synthetic multiline, grouped alias and namespace import cases. See [Phase 6](#phase-6-release-validation) for separate upstream results.

**React fixture issue.** The original grouped case expects `render` to move from `react-dom/test-utils` to `react`. Neither pinned module exports it. The original case stays in the report and the rule skips it. The corrected v2 set changes only this case to import `act` under two local names.

### Phase 2 Angular conditional aliases

Phase 2 reached **5/8 (62.5%)** on both sets. All five attempted edits matched their expected output and all four controls remained unchanged in each set.

Use `automigrate rules learn --before examples/before --after examples/after` with two or more matching HTML pairs that vary the condition, alias and element content. For example, `<div *ngIf="user as u">{{u}}</div>` becomes `@if (user; as u) { <div>{{u}}</div> }`. Keep plain conditionals in a separate training set.

The default alias rule ID is `angular_ngif_alias`. Test the returned revision with `automigrate rules test angular_ngif_alias --version 1` for a first revision. Approval requires manual review. Existing plain rules retain their original scope. The alias rule wraps one outer host and preserves nested markup, including inner conditionals. Async pipes in the outer condition, fallback templates and template references stay outside this rule.

### Phase 3 grouped import previews

The [case report](tests/release/rule-coverage.json) tracks three overlapping sets. Each has four unchanged controls and zero false positives.

| Set | Correct edits | Coverage |
| --- | --- | --- |
| Original, including the invalid React case | 7/8 | 87.5% |
| Corrected v2 | 8/8 | 100% |
| Expanded synthetic examples | 8/8 | 100% |

The [corrected browser run](tests/release/grouped-results.json) checks grouped exports in the pinned React, Vue and Preact packages before and after migration. React checks that two local names refer to the same function. Vue checks `ref` and `computed`. Preact checks `createElement` and `Component`. These small examples measure rule output and selected exports. They do not measure full project migration success.

Use `rules derive` with a new ID and at least two different grouped examples showing the same moved and retained names. Both a version-matched guide and codemod must mention the source, destination and every moved name. Existing single-import approvals keep their original scope.

For a partial move, show the retained import first and the moved import second, each on its own line. For example, a pair can change `import { go as run, stay } from 'old';` into the following two lines. Vary the local alias in the second pair.

```ts
import { stay } from 'old';
import { go as run } from 'new';
```

Grouped rules preserve aliases and keep inline type bindings on the source module. Unknown value names, duplicate local bindings, existing destination imports, and comments inside a group that needs splitting go to review. Partial moves remain preview-only.

### Phase 4 coordinated TypeScript migrations

Use `rules coordinate` for a **previously approved import rule** after installing its exact target package version. The project needs a root `tsconfig.json` and destination declarations that resolve inside the target package. For example, if the approved Vue rule moves both `ref` and `computed`, Reforge can update a component's direct import and a shared module's named re-export together. Consumers of that shared module keep their local names.

```sh
automigrate rules coordinate vue_group --version 1 --project ./app
automigrate rules coordinate vue_group --version 1 --project ./app --apply-plan PLAN_FROM_PREVIEW
automigrate rollback ./app --run-dir RUN_DIR_FROM_APPLY
```

1. Review each diff and the affected consumers, including transitive imports through shared modules. The first command type-checks proposed changes in memory without writing source files.
2. Pass the returned `plan` digest to apply. Reforge rejects stale plans, backs up the selected files and checks the TypeScript project again after writing. A failed check restores the batch. Concurrent edits are preserved and reported for manual recovery.
3. Keep the returned `run_dir` for an optional later rollback. The rollback command restores the entire run after checking the backup and file hashes.

This command handles complete named moves within one TypeScript project. One rule covers either single bindings or groups. Wildcard re-exports, partial moves, mixed binding shapes and project references require review. Files excluded from the TypeScript program, framework templates and runtime behaviour are outside the compiler check. Run the application's own tests before release. The original source-version `rules preview` command stays read-only.

### Phase 5 local AI fallback and recovery

Add `--fallback-model` to `rules derive` when reviewed examples move overlapping groups of names between the same two modules. Reforge tries the usual exact match first. If that succeeds, it never contacts the model.

```sh
automigrate rules derive --framework vue --from-version 2.6.14 --to-version 3.5.22 --before examples/before --after examples/after --id vue_combined --fallback-model qwen2.5-coder:3b --retries 2
```

For example, use three matching file pairs that move `ref, computed`, `computed, watch` and `watch, ref` from `@vue/composition-api` to `vue`. Only the module path should change. Each name must occur in two distinct groups. The groups must connect through shared names, with at most 24 unique names. A version-matched guide and a separate codemod must each mention both modules and all moved names.

The local Ollama endpoint receives module names, grouped symbols, framework, versions and validation feedback. It receives no file contents. Reforge accepts only a structured proposal matching the observed names. Invalid responses get one retry by default, configurable from zero to two. Unsupported changes, model refusal, failed replay or exhausted retries return `human_review` with exit code 2 and save no rule.

Reforge replays the paired changes and checks a new combined import with aliases, negative cases and a second pass. Successful new revisions stay inactive. Use `automigrate rules inspect vue_combined` to see the model and correction history. Run `automigrate rules test vue_combined --version 1` for the first revision before manual approval. Retesting uses the stored examples without contacting the model. Recovery does not edit project files.

### Phase 6 release validation

The [controlled cases](tests/release/rule-coverage.json) remain at 7/8 on the historical set and 8/8 on both corrected v2 and expanded sets. All four controls per set stayed unchanged. The [browser benchmark](tests/release/grouped-results.json) passed all four framework fixtures and three grouped export checks.

**How often did these same learned rules change upstream files?** The [source-only run](tests/release/upstream-results.json) checked 1,216 files across four pinned archives. Of the 131 files containing the target syntax, two changed. A second pass produced no further edits.

| Framework and upstream tag | Files scanned | Pattern matches | Files changed | Observed limitation |
| --- | ---: | ---: | ---: | --- |
| [Angular ng-bootstrap 15.1.2](https://github.com/ng-bootstrap/ng-bootstrap/tree/15.1.2) | 987 | 114 | 0 | The learned rules expect a single outer conditional div. The sample includes archived demos. |
| [React Hooks Testing Library v8.0.1](https://github.com/testing-library/react-hooks-testing-library/tree/v8.0.1) | 52 | 2 | 2 | Both diffs only move the act import in the DOM and server helpers. |
| [Vue Apollo v4.0.0-alpha.4](https://github.com/vuejs/apollo/tree/v4.0.0-alpha.4) | 151 | 11 | 0 | Imports include additional names and mixed bindings outside the learned examples. |
| [Preact Compat 3.19.0](https://github.com/preactjs/preact-compat/tree/3.19.0) | 26 | 4 | 0 | CommonJS require calls are outside the named import rules. |

These counts measure file matches. They do not establish how many edits were necessary or whether the upstream applications run after migration. The runner checks archive hashes, reads HTML for Angular and JS/JSX/TS/TSX for the other projects, and skips files of 300,000 bytes or larger. It looks for ngIf attributes or references to the source package in from and require expressions. It never runs these archives.

Separately, the [Angular application checks](tests/release/angular-repeat.json) used the built-in control-flow migrator on Tour of Heroes and Forms. Both built on Angular 20.3.0 before and after migration, produced matching Chrome interaction snapshots and had zero second-pass edits. These checks exercise the built-in migrator separately from the learned rules.

To reproduce with the repository installed, Angular baseline dependencies, npm and Chrome available, run the following from the repository root. The first two commands refresh their JSON reports. The third prints the corrected browser report. A manual run of the Upgrade validation workflow also collects all four reports as the rule-coverage artifact.

```sh
python -m tests.release.upstream_coverage
python -m tests.release.angular_repeat
python -m tests.release.learning_benchmark
python -m pytest -q tests/test_rule_coverage.py
```

## Fully automatic rule generation

**Estimated effort is 20 weeks, or 600 hours at 30 hours per week.** This roadmap builds on the existing knowledge store, project graph and reviewed rules. The first milestone covers selected migrations in Angular, React, Vue and a fourth framework. Wider coverage requires suitable parsers, examples and validation environments for each ecosystem.

| Phase | Timeline | Implementation | Completion check |
| --- | --- | --- | --- |
| 1. Automatic knowledge collection | Weeks 1–3 · 90 hours | Collect official guides, GitHub releases, changelogs, deprecations, breaking changes, codemods and paired examples. Store source URLs, hashes, locations and version ranges for retrieval. Treat downloaded code as data. | Sync multiple frameworks, repeat without duplicates and retrieve evidence offline for a specific version pair. A failed refresh preserves the previous collection. |
| 2. AST analysis and comparison | Weeks 4–6 · 90 hours | Connect native compilers and Tree-sitter parsers. Compare before and after trees, classify additions, deletions, renames and edits, and trace cross-file dependencies. Identify repeated patterns and variable expressions. | Produce reproducible structural differences with source locations for single-file and multi-file fixtures. Flag unresolved or ambiguous matches. |
| 3. Automatic rule generation engine | Weeks 7–10 · 120 hours | Generalise repeated differences into typed placeholders, matching conditions, allowed edits, exceptions and safety checks. Record evidence and confidence. Detect duplicates and conflicts. | Generate inactive rules for single-file and coordinated multi-file edits. Test unseen examples and reject unsupported operations or conflicting rules. |
| 4. LLM-assisted generation | Weeks 11–13 · 90 hours | Supply relevant documentation, tree differences and graph facts to configurable local or opt-in cloud models. Request structured proposals and positive and negative tests for complex API or architectural changes. Use validation feedback for bounded retries. | Reject invalid or executable output. Reproduce a corrected proposal and route unresolved changes to review. Keep project data local unless explicitly authorised. |
| 5. Automatic testing and approval | Weeks 14–17 · 120 hours | Run isolated syntax, compilation, regression and browser comparisons. Check edge cases, unrelated code and a second run with no changes. Define an explicit low-risk policy with audit and rollback records. | Only eligible low-risk rules passing every check can activate automatically. Failed, uncertain and high-risk changes stay blocked for review. Demonstrate rollback. |
| 6. Continuous learning and framework onboarding | Weeks 18–20 · 90 hours | Track new releases, verified outcomes, failures and reviewed developer corrections. Version and retire rules. Package reusable onboarding configurations and benchmark Angular, React, Vue and a fourth framework. | Publish rule accuracy, coverage and migration success rates on held-out projects. Demonstrate onboarding, a release refresh and retirement of a stale rule. |

Automatic promotion is opt-in and limited to the [Phase 5 policy](#phase-5-automatic-testing-and-approval). Other rule families still require explicit review.

### Phase 1 collection commands

Run the following from the updated checkout. Only the sync command needs network access. Use `--framework angular`, `react` or `vue` to refresh one collection. Omitting the flag keeps the Angular default.

```sh
automigrate docs sync --framework all
automigrate docs list
automigrate docs search "act" --framework react --from-version 18.3.1 --to-version 19.2.4
automigrate docs search "createApp" --framework vue --from-version 2.7.16 --to-version 3.5.22
```

Angular retains its 20.3.0 target filter. The [React and Vue catalog](automigrate/knowledge/catalog.py) uses the exact version pairs above. It includes guides, GitHub release notes, codemod source and examples. React input and output files and Vue inline tests are indexed as text. They still require structural comparison before being used as training pairs. Refreshes update matching records in place. If one download fails, the entire requested refresh rolls back. New releases require a catalog update.

### Phase 2 structural comparison

Install the updated Python dependencies and compiler fixture using the repository instructions below. Compare two files or two directories with matching relative paths.

```sh
automigrate compare ./before/card.tsx ./after/card.tsx
automigrate compare ./before ./after
```

The command emits JSON without changing either input. Tree-sitter compares JavaScript, JSX, TypeScript, TSX, Python, HTML and Vue files. Directory comparisons also use the TypeScript, Angular and Vue compiler graph to trace affected consumers on both sides. Python comparisons currently cover syntax only. A file moved to a new path appears as a deletion and an addition.

- `changes` lists edits with source text, one-based lines and UTF-8 byte columns. Treat the output as project source data.
- `patterns` groups repeated identifier substitutions and records call arguments where available. These are candidate renames, not proof that two identifiers refer to the same symbol.
- `review` records parse failures, unresolved dependencies and ambiguous alignments. Inspect these before using examples for rule generation. Comparing files does not register or execute a rule.

### Phase 3 rule inference

Use `rules infer` with paired JS, JSX, TS or TSX files, or two directories with matching relative paths. The first supported operation renames one named import and all direct calls to it. Supply at least two distinct argument lists with the same number of arguments. Keep the rest of the source identical. Use small examples without secrets because the registry stores their full text and SHA-256 evidence.

For example, start with this fictional `ui` package in `before.ts`. In `after.ts`, replace all three occurrences of `oldLabel` with `formatLabel`.

```ts
import { oldLabel } from 'ui';
oldLabel(user.name);
oldLabel(readTitle());
```

```sh
automigrate rules infer --id ui_label --framework ui --from-version 1.0.0 --to-version 2.0.0 --before before.ts --after after.ts
automigrate rules inspect ui_label --version 1
automigrate rules test ui_label --version 1
```

Use the version returned by inference. Inspect the package, selector, argument slots, observed syntax types and examples. The confidence score reflects example diversity only. It starts at 0.50, adds 0.10 per distinct argument list up to four and adds 0.05 for multiple changed files. It cannot activate a rule. Verify the replacement API against the intended release before approval.

Testing replays the examples, checks an unseen call and negative cases, reparses output and checks a second pass. After review, run `automigrate rules approve ui_label --version 1` and `automigrate rules preview ui_label --version 1 --project ./app`. Preview checks the installed package version and returns coordinated diffs without writing project files. An unsafe match blocks the entire preview. Aliases, mixed imports, name collisions, indirect calls, nested calls to the same API and spread arguments require review. This rule family does not compile or execute examples, edit Vue single-file components or support `rules apply`.

### Phase 4 model-assisted proposals

Use the Phase 3 example pair, a project directory with resolvable imports, and a local guide that mentions both API names in one passage. For the fictional example, put a sentence such as “Replace oldLabel with formatLabel and preserve its argument” in `ui-guide.md`. Start Ollama with an installed model. The default is `qwen2.5-coder:3b`.

```sh
automigrate docs ingest ./ui-guide.md --framework ui --migration rename_call --kind guide --source-range "==1.0.0" --target-range "==2.0.0"
automigrate rules assist --id ui_label --framework ui --from-version 1.0.0 --to-version 2.0.0 --before before.ts --after after.ts --project ./app --query "oldLabel formatLabel" --retries 1
```

Inspect and test the returned version using the Phase 3 commands. A new proposal stays inactive. The model proposes a rename, fresh argument paths and a negative case from a fixed list. Reforge builds test inputs locally, checks them against the parser and compares the proposed rename with the training edits. It never runs model-provided code. Use `--retries 0` through `--retries 2` to limit corrections after the initial response.

Ambiguous changes, unresolved project references, unsupported architectural migrations and exhausted validation attempts return JSON with `status` set to `human_review` and exit code 2. The review may include suggested steps. No candidate is saved in these cases. Model-assisted rules use the same preview-only restrictions as other named API renames.

The default endpoint is local Ollama on 127.0.0.1 port 11434. To opt into an external chat-completions provider, set `REFORGE_CLOUD_KEY` and supply `--allow-cloud`, `--cloud-url` with the complete HTTPS endpoint and `--model`. Only use a trusted endpoint. The request includes version information, identifier names, syntax and dependency summaries, up to three documentation excerpts and validation feedback. Review the sensitivity of these inputs first.

### Phase 5 automatic testing and approval

Run `npm ci --prefix fixtures/angular-baseline --ignore-scripts` after updating the checkout. The promotion check uses the Angular 20.3.0 compiler fixture, esbuild, Playwright Core and an installed Chrome browser.

The first policy, `angular-single-host-v1`, covers deterministic external-template `*ngIf` conversions for exactly one of `div`, `p`, `span`, `section` or `article`. Use at least two distinct UTF-8 example pairs without a byte order mark. Keep the tag the same and vary both condition and content. Wildcards, model proposals, cross-file rules, missing evidence and host changes go to human review. Confidence scores cannot bypass these checks.

```sh
automigrate rules learn --id div_if --before ./examples/before --after ./examples/after
automigrate rules promote div_if --version 1
automigrate rules history div_if
automigrate rules rollback div_if --version 1
```

Use the revision returned by learning. Promotion checks the newest inactive or tested revision against stored example hashes, conflicts, positive and negative cases, an independent example and a second pass. Only controlled fixtures reach the compiler and browser. The checks render both server states and compare the original and transformed templates in Chrome through visible, hidden and visible-again states. A neighboring element must stay unchanged.

Passing every check activates the revision in the registry. A failed check returns `human_review` with exit code 2 and preserves any previously active revision. History includes UTC timestamps, revision hashes, checks and decisions. Rollback disables the promoted revision and restores its predecessor only if the predecessor's approval is unchanged and conflict-free. These commands do not modify project files. Use the separate project rollback command for edits already applied.

Set `REFORGE_BROWSER_TESTS=1` to include the real promotion and rollback test in pytest, as in the Windows validation workflow.

### Phase 6 release tracking and reviewed corrections

Run `automigrate rules refresh` to check the npm latest tags for all [framework profiles](automigrate/frameworks.json). Each successful refresh records the observed versions in the local rule database. The first comparison uses the profile target. Later checks use the last observation. The review list includes older, non-retired rule revisions even if the release has not changed since the last check. A new release never changes a rule's supported versions or approval status.

For example, after reviewing an outdated rule called `div_if`, retire it and learn from two or more corrected HTML pairs with matching relative paths.

```sh
automigrate rules refresh --framework angular
automigrate rules retire div_if --version 1 --reason "Incorrect output on reviewed templates"
automigrate rules correct div_if --version 1 --before examples/before --after examples/after --reviewer maintainer --reason "Reviewed additional div cases"
automigrate rules test div_if --version 2
automigrate rules history div_if
```

Retirement is permanent for that revision. Corrections start from the latest revision and create an inactive version with the same scope and a link to its predecessor. Correcting an active rule leaves it active until explicitly replaced or retired. Import moves still require matching guide and codemod evidence. History includes test results, execution outcomes and reviewer-supplied reasons. Keep sensitive information out of those reasons.

**Onboarding a framework.** Add a profile with its npm package, baseline target and permitted import destination, then test discovery and a versioned import example. Preact demonstrates this with `preact` and `preact/compat`. Profiles enable discovery, release tracking and import inference. Full project upgrades still require an upgrade plugin and validation fixtures.

**Held-out benchmark.** The [recorded run](tests/release/learning-results.json) covered Angular conditionals, React `act`, Vue `ref` and Preact `createElement`. Four of four attempted edits were correct (100% accuracy). The rules handled four of eight required edits (50% coverage) and preserved all four unrelated cases. Angular aliases and grouped imports still require review. All four small browser fixtures passed before and after the supported edits (4/4). These fixtures isolate one migration step per framework. They do not measure whole-application upgrade success.

To reproduce, install the repository and Angular baseline dependencies, make Chrome and npm available, then run `python tests/release/learning_benchmark.py` from the repository root. The runner uses temporary npm installations and compares controlled examples in headless Chrome. Vue 2 plugin registration is supplied by the fixture.

## Generalising Reforge in six phases

**Estimate of 17 weeks for the first multi-framework release.** Build on the existing adapter registry, project graph and rule learner. Start with Angular as the regression baseline, then use React and Vue to check which parts can be shared. Each phase below can be requested separately by number under this roadmap.

| Phase | Schedule | Work | Completion check |
| --- | --- | --- | --- |
| 1. Shared migration engine | Weeks 1–2 (2 weeks) | Extract workspace copying, step execution, reporting and checkpoints from the Angular runner. Keep runtime selection, dependency changes and migrations in adapter hooks. | Angular CLI behaviour and existing checkpoints still work. A test adapter completes, fails and resumes through the same engine. |
| 2. Framework detection | Week 3 (1 week) | Extend registry detection with manifests, lockfiles, configuration and source evidence. Report framework, version, language and package manager per application. | Fixtures cover single, mixed, ambiguous and unknown projects. Show evidence and allow explicit selection before editing. |
| 3. Project analysis | Weeks 4–6 (3 weeks) | Connect framework parsers to a shared graph of files, symbols, imports, components and templates. Keep syntax details in each parser. | Angular, JSX/TSX and Vue fixtures produce expected dependencies and impact queries. Report unresolved references and test incremental updates. |
| 4. Rule generation | Weeks 7–10 (4 weeks) | Derive candidate rules from versioned guides, official codemods and verified before/after examples. Record provenance, match conditions and unsafe cases. | Require review, positive and negative tests, and a second run with no further changes before enabling a rule. |
| 5. React and Vue plugins | Weeks 11–14 (4 weeks) | Extend the React scaffold first, then add Vue. Document a supported version pair, package constraints, migration and validation commands for each. | Each plugin previews and executes a documented upgrade on a sample app without framework branches in the engine. |
| 6. Cross-framework validation | Weeks 15–17 (3 weeks) | Automate installs, builds, tests, browser comparisons, failure recovery and rollback in CI. Publish a support matrix and example reports. | All three frameworks pass their declared paths. Injected failures preserve the input and resume from a validated copy. |

## Cross-framework validation

These are the release samples for single npm applications. The table describes tested paths and browser checks. It does not establish compatibility with arbitrary applications, other package managers or other browsers.

| Sample and example report | Upgrade path | Headless Chrome comparison | Recovery exercise |
| --- | --- | --- | --- |
| [Angular Tour of Heroes](tests/release/examples/toh-pt2-report.json) | 16.2.12 → 17.3.12 → 18.2.14 → 19.2.15 → 20.3.0 | Select a hero and edit the name | Uninterrupted run |
| [Angular Forms](tests/release/examples/forms-report.json) | Same five versions | Required field validation and form submission | Fail at 17, resume from 16, roll back to 19 and repeat 20 |
| [React](tests/release/examples/react-report.json) | React and React DOM 18.3.1 → 19.2.4 | Compare rendered text after switching to createRoot | Fail at 19, resume from 18, roll back to 18 and repeat 19 |
| [Vue](tests/release/examples/vue-report.json) | 2.7.16 → 3.5.22 | Compare rendered text after switching to createApp | Fail at 3, resume from 2, roll back to 2 and repeat 3 |
| [Vue shared module](tests/release/examples/vue-shared-report.json) | 2.6.14 with @vue/composition-api 1.7.2 → 3.5.22 | Render a label through a shared isRef helper | Fail at 3, resume from 2, roll back to 2 and repeat 3 |
| [Preact](tests/release/examples/preact-report.json) | 8.5.3 with preact-compat 3.19.0 → 10.26.4 | Click a shared component's button and verify Start changes to Updated | Fail at 10, resume from 8, roll back to 8 and repeat 10 |
| [React multi-entry](tests/release/project-wide.json) | 18.3.1 → 19.2.4 | Check both mounts and the shared API | Fail at 19, resume from 18, roll back to 18 and repeat 19 |
| [React API form](tests/release/examples/react-api-report.json) | 18.3.1 → 19.2.4 | Check form input, request body, confirmation and navigation | Reject a wrong payload at 19, resume, roll back to 18 and repeat 19 |

The [GitHub Actions workflow](.github/workflows/upgrade-validation.yml) runs the Python tests and eight Windows browser jobs on pull requests, pushes to main and manual dispatch. Each browser job builds the sample, runs its tests and compares snapshots. A failed stage must stay out of the validated history. Replay must produce a new copy with the same browser result. Each successful job uploads its JSON report.

To reproduce the checks, install the checkout and its compiler fixture below, then run these commands with Chrome available. Use fresh output directories outside the checkout. Replace the Node 18 directory with your local installation. The Angular examples are downloaded from the pinned upstream source and checked against reviewed hashes.

```powershell
python -m pytest -q
python tests/release/upgrade_path.py --work ../angular-checks --node18 C:/tools/node18
python tests/release/plugin_paths.py --work ../plugin-checks
python tests/release/plugin_paths.py --case project-wide --work ../react-multi-checks
```

Use `--case forms` or `--case toh-pt2` for one Angular example and `--case react` or `--case vue` for one plugin example. The injected failures are expected. A successful run exits with code zero and writes a fresh sample report in the work directory.

## Install and run

Use Python 3.11 or later in an activated virtual environment. The reference environment uses Python 3.11, Node 22.18.0 and npm 10.9.3. Install the target project's dependencies first. Its test script should run once, build the application and return a failing exit code on errors.

### From the wheel

Run these PowerShell commands from the directory containing the wheel. The parser bridge ships in the wheel and uses a separately installed Angular compiler. Keep the compiler directory outside your migration target.

```powershell
python -m pip install ./automigrate-0.4.0-py3-none-any.whl
npm install --prefix ./reforge-compiler --ignore-scripts @angular/compiler@20.3.0 @angular/compiler-cli@20.3.0 @angular/core@20.3.0 @angular/common@20.3.0 @angular/platform-browser@20.3.0 @angular/platform-server@20.3.0 typescript@5.9.2 zone.js@0.15.1 rxjs@7.8.2 @vue/compiler-sfc@3.5.22 esbuild@0.25.10 playwright-core@1.55.0
$env:REFORGE_ANGULAR_ROOT = (Resolve-Path ./reforge-compiler).Path
automigrate ingest --framework angular
```

On macOS or Linux, set the same variable with `export REFORGE_ANGULAR_ROOT="$PWD/reforge-compiler"`. You can also point it to an existing installation containing `node_modules/@angular/compiler` at the verified version.

### From the repository

```sh
python -m pip install -e ".[dev]"
npm ci --prefix fixtures/angular-baseline --ignore-scripts
```

The checkout uses the fixture compiler by default. Build the wheel and source archive with `python -m build`. The optional `evaluation` extra installs the experimental evaluation dependencies.

### Detect applications before migration

Run `automigrate detect ./workspace` for a read-only JSON inventory. Reforge looks for Angular, React and Vue in manifests, configuration, source files and npm lockfiles. Each entry reports the application path, evidence, observed languages and package managers. The `declared` field shows the requested dependency range. The `version` field shows the npm lockfile version when available. Yarn, pnpm and Bun lockfiles identify the manager only.

For a workspace with nested applications, pass one application directory to `scan`, `dry-run` or `migrate`. If several frameworks match the same application, review the evidence and select one explicitly, for example `automigrate scan ./apps/shop --framework react`. Detection is heuristic. The `registered` field indicates a file migration adapter. The separate `upgrade_plugin` flag indicates staged dependency upgrade support. Vue currently supports staged upgrades only.

### React and Vue upgrades

Use a trusted single npm application with a v2 or v3 package-lock.json, direct dependencies pinned in the lockfile as below, and noninteractive build and test scripts. Install the compiler fixture above. Choose one entry file named src/main or src/index with a .js, .jsx, .ts or .tsx extension.

| Plugin | Tested package versions | Recognised entry point |
| --- | --- | --- |
| React | react and react-dom 18.3.1 → 19.2.4 | A default react-dom import and a standalone `ReactDOM.render(<App/>, container)` become [createRoot](https://react.dev/blog/2024/04/25/react-19-upgrade-guide) from react-dom/client and a render call. |
| Vue | vue 2.7.16 → 3.5.22 | A default Vue import and `new Vue({render: h => h(App)}).$mount('#app')` become [createApp](https://v3-migration.vuejs.org/breaking-changes/global-api.html) and a mount call. |

```sh
automigrate upgrade ./react-app --framework react --target 19 --dry-run
automigrate upgrade ./react-app --framework react --target 19 --output ./react-result
automigrate upgrade ./vue-app --framework vue --target 3 --dry-run
automigrate upgrade ./vue-app --framework vue --target 3 --output ./vue-result
```

Preview shows the proposed entry diff without installing packages. Execution runs npm ci in a baseline copy and npm install with strict peers in a new target copy, then applies the entry edit. Both copies must pass `npm run build` and `npm run test`. Review the last validated path in upgrade.json. Repeat with `--resume` after an interruption or use `--rollback-to 18` for React or `--rollback-to 2` for Vue. Project scripts run with your account permissions.

The plugins stop on unsupported mount patterns, such as React callbacks or extra Vue instance options. They do not migrate routers, framework-specific build tools, typings, server rendering or arbitrary component APIs. Use `python tests/release/plugin_paths.py` with Chrome and npm to reproduce the minimal browser checks. Each example builds with esbuild and asserts the same rendered text before and after the migration.

### Analyse component dependencies

Run `automigrate graph ./app` to see which files import and render components. Use `automigrate impact ./app --file src/Card.vue` or `automigrate impact ./app --file src/Card.tsx` to list affected files. Reinstall the compiler fixture with `npm ci --prefix fixtures/angular-baseline --ignore-scripts` after updating an existing checkout.

The graph connects Angular templates, JSX/TSX component tags and Vue single-file components. Vue support covers direct imports in script setup and static Options API component registrations. The compiler reads scripts and templates without executing application code. Review unresolved references and diagnostics before planning edits. Global registration, runtime component selection, external Vue blocks and template preprocessors may need manual review.

### Derive a shared import rule

The first shared rule moves a single named value import to a framework package (`react`, `vue` or `@angular/core`). It preserves the local name, aliases and the rest of the file. For supported target-version projects see [coordinated TypeScript migrations](#phase-4-coordinated-typescript-migrations). The Angular control-flow and signal-input rule families retain their existing execution paths.

Prepare two matching directories containing at least two distinct before/after pairs of JS, JSX, TS or TSX files. Each pair must change only the same module string for the same symbol. For example, one pair can use a plain named import and another can use an alias. Use small, non-sensitive examples because the registry stores their full text.

The following example assumes a reviewed React guide and official codemod saved locally. Replace the version numbers with those justified by your sources. Each source needs a passage naming the original package, destination package and symbol. Reforge checks the version ranges and names, and saves source locations and hashes. It reads codemods as text. Reviewers must verify authenticity, direction of the change and API compatibility.

```sh
automigrate docs ingest ./guide.md --framework react --migration move_import --kind guide --source-range "==18.3.1" --target-range "==19.0.0"
automigrate docs ingest ./codemod.js --framework react --migration move_import --kind codemod --source-range "==18.3.1" --target-range "==19.0.0"
automigrate rules derive --framework react --from-version 18.3.1 --to-version 19.0.0 --before ./examples/before --after ./examples/after --id react_import
automigrate rules inspect react_import --version 1
automigrate rules test react_import --version 1
```

Review the exact revision returned by `derive`. Testing checks the training pairs, a held-out alias, unsafe cases, syntax and a second pass with no further edits. After review, run `automigrate rules approve react_import --version 1` and `automigrate rules preview react_import --version 1 --project ./app`. Preview checks the installed source version and returns diffs and files for manual review. Single-binding rules exclude type-only, mixed, namespace and duplicate imports. See [grouped import previews](#phase-3-grouped-import-previews) for partial moves. Vue single-file components and dynamically loaded modules are outside this rule's scope. Rule tests do not certify application behaviour.

### Automatic Angular upgrades

Use a trusted single Angular CLI application with angular.json, package-lock.json and noninteractive npm build and test scripts. Copies isolate file changes but scripts run with your account permissions. Allow disk space for a full installation per major. Use Node 22.18.0 and npm 10.9.3 on PATH plus a Node 18.20.x binary directory for Angular 16 and 17.

```powershell
automigrate upgrade ./app --target 20 --dry-run
automigrate upgrade ./app --target 20 --output ./upgraded --node18 C:/tools/node18 --control-flow
```

1. Preview the lockfile, peer constraints and pinned target packages offline. A preview cannot guarantee a successful install.
2. Start with a new output directory outside the input. Validate the baseline with npm ci, then install one major at a time through 20. See the [version matrix](automigrate/adapters/angular/dependencies.py).
3. Run local CLI and core migrations for each version range. Optional `--control-flow` uses the compiler setup above at 20. Other modernizations remain separate.
4. Query public npm metadata for directly declared Material, CDK and NgRx packages. Reject incompatible peers and deprecated candidates. Review unsupported packages manually. npm checks the final tree with strict peers.
5. Build and test each copy. Inspect failure.json for guidance. Add `--suggest MODEL` to request local Ollama advice using only the stage and Angular major. Transient npm connection failures get one retry. Repeat the same command with `--resume` to retry from the last validated copy. Use `--rollback-to 18` instead to reset the active history to a validated major. Later copies remain on disk. Changed input requires a fresh output.
6. Review the last path in upgrade.json and compare it with the original before adopting the result. Generated directories, reports, Git metadata and node_modules are excluded from copies. Symlinks are unsupported.

To reproduce the two public example checks with Chrome installed, run `python tests/release/upgrade_path.py --work ../fresh-check --node18 C:/tools/node18` with the installed CLI on PATH. This downloads checksum-verified sources and uses npm, ngc and headless Chrome. The Forms case deliberately fails once, resumes, rolls back and retries. Production applications, multi-project upgrades, arbitrary libraries and other package managers remain unverified.

### Run a migration

Replace `./my-project` with the application directory. Start with a clean working tree. Use the run directory printed by the migration for the last two commands.

```sh
automigrate scan ./my-project --json-output
automigrate dry-run ./my-project
automigrate migrate ./my-project --max-retries 1
automigrate report ./reports/RUN_ID
automigrate rollback ./my-project --run-dir ./reports/RUN_ID
```

Dry runs write a plan under `reports/` without editing templates. Use `--output-dir` to change the destination. Check the JSON summary for `flagged_for_review` even when the CLI exits successfully. Review tickets are local Markdown files in the run's `review/` directory. A repeat scan may still list files awaiting review.

## How approval works

The Angular adapter parses template bindings with the Angular compiler. A LangGraph workflow stages one candidate at a time, checks the result, and either applies the edit or restores the original. The CLI calls Python tool functions directly. A separate MCP server exposes individual tools.

| Signal | Points |
|---|---:|
| Deterministic edit | 40 |
| Static warning-marker check (reported as AST) | 10 |
| TypeScript check | 15 |
| ESLint check when configured | 10 |
| Project tests | 20 |
| Template verification heuristics | 5 |

The default threshold is 90. A failed check blocks approval and skipped checks earn zero points. Tests must pass. Secret findings immediately require review. The Angular compiler also reparses generated edits independently of the score. The project test script determines whether a real Angular build runs.

For async-pipe proposals, configure Ollama with `OLLAMA_BASE_URL` (default `http://127.0.0.1:11434`), `OLLAMA_MODEL` (default `qwen2.5-coder:7b`) and `OLLAMA_TIMEOUT_SECONDS` (default 60 per network operation). The configured server receives template text and migration guidance. All model proposals require human review. The approval threshold for deterministic edits is configurable with `CONFIDENCE_AUTO_APPROVE_THRESHOLD`.

The 0.3.0 wheel includes [inline templates](#phase-2--template-migration), [standalone conversion](#phase-3--typescript-and-standalone-migration), [modern APIs](#phase-4--modern-angular-features-and-apis) and [paired rules](#phase-5--advanced-automatic-rule-generation). React remains experimental.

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
| Async aliases | Model proposal with mandatory review | Prompt, retry and review tests |
| Explicit then/else and unsupported loop bindings | Direct review | Outside automatic coverage |

The [legacy template](fixtures/angular-baseline/before.html) and [handwritten target](fixtures/angular-baseline/after.html) compile as separate Angular components. The [server rendering tests](fixtures/angular-baseline/render.test.mjs) compare both against expected HTML for two input states. The release suite also compares generated edits against this reference.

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

Automatic fallback inlining requires a single use of a static sibling template in the same scope. Shared or unresolved references, implicit closing tags, and mixed or dynamic switch cases require review. One uncertain match preserves the entire file.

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

The catalog uses the baseline's package manifest and lockfile, copied by the release suite. Both projects run `ngc` and Node rendering tests via `npm test`. These two fixtures cover external HTML. See the release matrix below for additional coverage.

### Phase 6 — Package and prepare the release

**Week 10 · 30 hours**

Build the distribution and install it in a clean environment outside the source checkout. Verify that bundled Angular migration documentation is included. Repeat the documented workflow against a supported fixture using the installed CLI. Update the README, support matrix, quick start, and release notes to reflect verified behavior. Run the full Python suite and Angular release checks, record results and remaining verification limits, and prepare release artifacts for review.

**Done when** a clean install completes the documented workflow, the distribution includes the migration guides, and the README agrees with the tested behavior.

Re-estimate after Phase 1 once the version matrix is set, and after Phase 3 once the parser has been tested against the hardest supported templates.

## Project intelligence and automatic rule generation

This second six-phase cycle builds on the Angular release. Angular is the reference implementation. The parser, index and rule contracts should also support a React proof of concept. The estimates assume one developer working 30 focused hours per week, **14 weeks (420 hours) plus two contingency weeks (60 hours)**. The tasks and commands below describe planned capabilities. Run each phase in order and record the checks and limitations before starting the next.

| Phase | Schedule | Hours | Deliverable |
|---|---|---:|---|
| 1. Structural analysis | Weeks 1–2 | 60 | Reusable project index |
| 2. Dependencies | Weeks 3–5 | 90 | Cross-file graph and impact queries |
| 3. Knowledge retrieval | Weeks 6–7 | 60 | Versioned migration sources |
| 4. Rule generation | Weeks 8–10 | 90 | Declarative candidate rules |
| 5. Validation and execution | Weeks 11–12 | 60 | Approved rule registry and coordinated edits |
| 6. Integration and release | Weeks 13–14 | 60 | Evaluated CLI workflow and distributions |

### Phase 1 — Project-wide structural analysis

**Week 1.** Add a project walker and a common parser interface. Read package manifests, lockfiles and workspace configuration. Identify frameworks, declared and installed versions, application roots, entry points and source directories. Ignore dependencies and generated output. Use the TypeScript compiler for TS, JS, TSX and JSX, and reuse Angular's template parser for HTML. Keep additional language parsers pluggable.

**Week 2.** Model files, declarations, functions, classes, imports, exports, decorators, modules, components and source locations. Associate inline and external templates with their owners. Store validated records in SQLite. Add `automigrate inspect PROJECT` and `automigrate index PROJECT --json-output` with incremental reuse.

**Acceptance.** Index both Angular fixtures and a multi-application workspace. Verify source locations, template ownership, version evidence, parser diagnostics and a save/reload round trip. Reuse unchanged analysis, invalidate changed files, remove stale entries and run the Angular regressions.

### Phase 2 — Dependency graph and symbol resolution

**Week 3.** Resolve imports, exports, barrel files and path aliases through the TypeScript project configuration. Build forward and reverse edges with explicit unresolved references.

**Week 4.** Use the TypeChecker and Angular template information to connect declarations, calls, inheritance, service injection, NgModules, templates, child components, shared references and routes. Preserve source locations and distinguish inferred relationships.

**Week 5.** Persist the graph, group cycles into strongly connected components, plan coordinated migration units and update impacted edges incrementally. Provide `graph`, `dependencies` and `impact` commands with Mermaid and GraphML exports.

**Acceptance.** Compare forward, reverse and impact queries with known fixture edges. Verify cycles, missing symbols, aliases, lazy routes, export validity and incremental results against a clean rebuild.

#### Using the project index and graph from source

Install the checkout with `python -m pip install -e ".[dev]"` and run `npm ci --prefix fixtures/angular-baseline --ignore-scripts`. The analysis bridges use both TypeScript and the Angular compiler from this installation. If you set `REFORGE_ANGULAR_ROOT`, that directory must contain both packages. Install the target application's own dependencies for TypeScript module resolution.

```sh
automigrate inspect ./my-project --json-output
automigrate index ./my-project
automigrate graph ./my-project
automigrate dependencies ./my-project --symbol UserComponent
automigrate dependencies ./my-project --file src/app/user.ts --reverse
automigrate impact ./my-project --file src/app/user.html
automigrate graph ./my-project --format mermaid
automigrate graph ./my-project --format graphml
```

`inspect` runs in memory. The other commands refresh `.reforge/index.sqlite3` in the target project. Source files stay unchanged. File paths in queries are relative to the project root. JSON edges point from consumer to dependency. Use `--reverse` to find consumers of a file or named symbol. Combine both filters to disambiguate names. Locations are one-based. Impact includes the selected file and all transitive consumers. Migration units list dependencies first and group circular imports together. These groups are planning information.

The graph resolves local TypeScript declarations using the nearest `tsconfig.json` or `jsconfig.json`. It records imports, re-exports, calls, inheritance, type references and literal dynamic imports. External library files are outside the graph. Inspect `unresolved` and `diagnostics` for incomplete coverage. Angular metadata, route and injection patterns use static syntax. Selector matching supports unique element selectors across the index, and named template references use file-local matching. These inferred links can overestimate impact when component or template scopes overlap.

On refresh, changed scripts and their previous consumers are resolved again. Changes to the script inventory or tracked project configuration trigger full script resolution. Template relationships are rebuilt from indexed facts. For a clean rebuild after external dependency changes, remove the generated index database when no commands are using it.

### Phase 3 — Version-aware migration knowledge

**Week 6.** Ingest official guides, release notes, deprecations, existing codemods, verified examples and user documentation. Record framework, applicable version ranges, source URL or path, retrieval date and content hash.

**Week 7.** Chunk by topic, combine keyword and embedding search, filter by version and rerank results. Evaluate BM25, Sentence Transformers, ChromaDB and a cross-encoder against a simple baseline. Cache locally and expose `docs ingest`, `docs search`, `docs sync` and `docs list`.

**Acceptance.** Return attributable passages for a predefined question set, reject incompatible versions, verify offline retrieval and measure retrieval quality before and after reranking.

#### Search migration sources

Run these commands in the same working directory after installing the current checkout. The default SQLite cache is `.reforge/knowledge.sqlite3`. Set `REFORGE_DOCS_DB` or pass `automigrate docs --db PATH` before the subcommand to share a cache between projects.

```sh
automigrate docs ingest --framework angular
automigrate docs ingest --framework react
automigrate docs ingest fixtures/angular-baseline/after.html --kind example --migration control_flow --source-range "==20.3.0" --target-range "==20.3.0"
automigrate docs sync --framework angular
automigrate docs list
automigrate docs search "ngFor trackBy" --framework angular --migration control_flow --from-version 20.3.0 --to-version 20.3.0
```

`docs ingest` reads bundled guides or one local UTF-8 file. Select `--kind guide`, `release`, `deprecation`, `codemod`, `example` or `user`. Codemods are indexed as text. Version ranges use Python packaging specifiers such as `>=17,<21`. Omitted ranges are unrestricted. Searches filter only the supplied versions, and include general sources alongside the selected migration. Source applicability is separate from the tested migration support matrix.

`docs sync` downloads the control-flow and standalone guides, control-flow codemod, NgIf deprecation source and release notes from the pinned Angular 20.3.0 repository. A failed refresh rolls back the entire sync. Results include the original URL or path, section heading, starting line, retrieval date, version ranges and SHA-256 digest of indexed content.

Search defaults to offline BM25. For semantic retrieval install `python -m pip install -e ".[knowledge]"`. Cache `sentence-transformers/all-MiniLM-L6-v2` and `BAAI/bge-reranker-v2-m3` locally first. Model loading is local-only. Hybrid mode combines BM25 and embedding rankings. Rerank mode scores the leading candidates with a cross-encoder. SQLite stores reusable embeddings and the optional Chroma backend builds a temporary collection from eligible passages.

```sh
automigrate docs search "preserve item identity" --mode hybrid
automigrate docs search "preserve item identity" --mode rerank
automigrate docs search "preserve item identity" --mode hybrid --backend chroma
python -m tests.evaluate_knowledge
```

The [offline benchmark](tests/evaluate_knowledge.py) uses six Angular and four React questions against bundled guides. Each question has one expected heading. These counts measure passage retrieval on this small corpus. Migration accuracy requires a separate evaluation.

| Retrieval mode | Expected heading first | Expected heading in top three |
|---|---:|---:|
| Keyword overlap | 6/10 | 8/10 |
| BM25 | 8/10 | 9/10 |
| Hybrid, SQLite vectors | 8/10 | 9/10 |
| Hybrid, Chroma vectors | 8/10 | 9/10 |
| Hybrid with cross-encoder | 10/10 | 10/10 |

The migration command still uses its bundled adapter guide. Connecting retrieved passages to rule generation and the planner is scheduled for Phases 4 and 6.

### Phase 4 — Automatic migration rule generation

**Week 8.** Define a versioned Pydantic schema for JSON or YAML rules. Include applicability, AST selectors, captures, preconditions, dependency constraints, allowed edits, validation, fallback and provenance.

**Week 9.** Compare parsed before-and-after examples, derive edit scripts and generalize varying subtrees into captures. Start with conditional wrapping and preserve unrelated attributes and children. Keep evaluation examples separate.

**Week 10.** Supply retrieved evidence, structural differences and graph facts to the LLM. Generate candidate rules and positive and negative examples. Reject invalid schemas and detect duplicates and conflicts. Implement `rules generate`, `rules learn`, `rules list` and `rules inspect`.

**Acceptance.** Generalize multiple examples into a reusable candidate with source references and explicit safety conditions. Store candidates inactive. Allow only declared transformation operations and reject executable model output.

#### Learn and inspect an inactive rule

The first rule family covers one external HTML element with a simple `*ngIf` in Angular 20.3.0. The Angular compiler checks that the target is a single `@if` block with the original condition and element. The learner captures the condition and element, removes the directive and describes wrapping the host. It restricts the host to a single tag when all examples use that tag. Examples with different tags produce a wildcard host. The supported edit operations and safety conditions come from a closed schema.

Create two directories containing matching relative HTML paths. Use at least two pairs with different conditions and elements. Keep independent evaluation examples in another directory.

| File | Before | After |
|---|---|---|
| `welcome.html` | `<div *ngIf="loggedIn">Welcome</div>` | `@if (loggedIn) { <div>Welcome</div> }` |
| `notice.html` | `<p class="notice" *ngIf="allowed">{{ title }}</p>` | `@if (allowed) { <p class="notice">{{ title }}</p> }` |

```sh
automigrate rules learn --before ./examples/before --after ./examples/after
automigrate rules list
automigrate rules inspect angular_ngif_to_if --version 1
```

For model-assisted generation, start Ollama with an installed model. The command uses built-in training pairs, retrieved passages and a summary of the supplied project's graph. It sends these to the configured model, checks the proposed directive and operation, and parses the model's additional positive and negative cases. Shared templates, aliases, async bindings and edits that change unrelated markup fall outside the automatic rule.

```sh
automigrate rules generate --project fixtures/angular-catalog --framework angular --migration control_flow --model qwen2.5-coder:3b
automigrate rules inspect angular_ngif_to_if
```

The default registry is `.reforge/rules.sqlite3`. Use `rules --db PATH` to select another registry. Inspection shows the scope, constraints, examples, provenance and required checks. Identical submissions reuse the existing version. Changed evidence under the same ID creates a new inactive revision. An overlapping selector under another ID is rejected. The standard `migrate` command continues to use built-in rules. Applying a learned Angular rule requires manual approval or successful policy promotion and a separate `rules apply` invocation.

### Phase 5 — Rule validation and execution

**Week 11.** Test candidates in isolated fixtures for matching, expected edits, negative examples, syntax, binding preservation, idempotence, conflicts, compilation and regression behavior. Include independently prepared unseen examples.

**Week 12.** Execute approved versions through adapters in dependency order. Stage multi-file edits together and roll back the whole group on failure. Record rule IDs and versions in reports. Expose `rules validate`, `rules test`, `rules approve` and `rules disable`.

**Acceptance.** Failed and unapproved rules stay inactive. Human approval enables a tested version. Disabling it prevents reuse. Demonstrate recovery after a partial multi-file failure and trace every edit to its rule.

#### Review and run a learned rule

From the repository root, install the Angular validation fixture and use the ID and version returned by `rules learn`. The target project needs Angular 20.3.0 installed and a working test suite.

```sh
npm ci --prefix fixtures/angular-baseline
automigrate rules validate angular_ngif_to_if --version 1
automigrate rules test angular_ngif_to_if --version 1
automigrate rules inspect angular_ngif_to_if --version 1
```

Validation checks the examples, scope and conflicts. Testing also verifies negative examples and repeat runs, compiles an independent template and renders it with the condition both true and false. Review the evidence and results before approving. A failed retest leaves the version inactive. Approval applies only to the tested content and version.

```sh
automigrate rules approve angular_ngif_to_if --version 1
automigrate rules apply angular_ngif_to_if --version 1 --project ./my-project
automigrate rules disable angular_ngif_to_if --version 1
```

Application follows graph dependency order and selects external HTML templates with exactly one known component owner and a single eligible root element. It backs up the group before writing, then checks the edits and runs the project tests. Failed or skipped tests trigger restoration. If another process changes a staged file, recovery preserves that edit and identifies the file for manual review. Each reported edit includes the rule ID, version and digest.

Disabling prevents further use until retesting and approval. To undo a successful run, use `automigrate rollback ./my-project --run-dir ./reports/RUN_ID` with the directory returned by `apply`.

### Phase 6 — Integration, evaluation and release

**Week 13.** Connect indexing, impact analysis, knowledge retrieval, rule generation, validation and execution to LangGraph, reporting and rollback. Provide a version-aware dry run that proposes missing rules and lists unsupported operations.

**Week 14.** Benchmark full and incremental analysis on larger Angular projects. Measure retrieval quality, model latency and token use. Demonstrate one React migration through the same contracts. Update architecture documentation and release notes, build distributions and verify clean installation.

| Proposed release metric | Target |
|---|---:|
| Supported file indexing coverage | ≥95% |
| Supported dependency resolution accuracy | ≥95% |
| Candidate detection precision | ≥95% |
| Generated rule success on held-out examples | ≥90% |
| Idempotence and rollback on release fixtures | 100% each |
| Incorrect automatic approvals and existing regression failures | 0 |

**Acceptance.** Publish measured results with dataset sizes, denominators and known limitations. Demonstrate the complete CLI path, graph-based impact analysis, approved rule reuse and recovery in a clean installation.

#### Phase 6 workflow and architecture

Run `automigrate rules dry-run ./my-project` before learning a rule and again after approval. This advisory LangGraph workflow updates local indexes and caches without changing application sources or registering proposals. It reads the installed Angular version, builds the project graph, retrieves compatible guide passages and checks external HTML templates in dependency order. The JSON shows affected files, matching approved versions, uncovered simple conditionals and unsupported operations. A proposal uses bundled pairs and passes through schema and example checks. It still needs the separate learning or generation, testing and approval steps above. The planner does not contact a model.

The execution graph rechecks the selected version and validates its examples. The execution step locks the registry, confirms approval again, runs the adapter and records reverse dependency impacts in `report.json`. The existing run directory supports rollback. Preview matches describe structural eligibility, so execution can still reject an edit during validation. The installed workflow needs TypeScript and the Angular compiler, runtime and server renderer listed in the wheel setup.

The React Router demonstration uses `get_adapter("react").get_rule_registry("router_v5_to_v6")` and the shared `apply_ast_transform` interface. It converts a complete standalone default function returning `<Redirect to="/home" />` into one returning `<Navigate replace to="/home" />`, updating the import. Dynamic destinations, extra props and surrounding code are excluded. This is a source transformation test only. The learned-rule workflow remains Angular-specific.

#### Local evaluation

Run `python -m automigrate.eval.release --model qwen2.5-coder:3b` with the fixture dependencies installed. Omit the model option for offline analysis and retrieval. The benchmark creates two temporary Angular component chains, each with one external template per component and one relative import per adjacent pair. Half the templates contain a simple condition and half contain aliases. Incremental analysis changes text in one template.

| Components | Indexed files | Expected local edges found | Correct positive predictions | Full analysis | Incremental |
|---:|---:|---:|---:|---:|---:|
| 100 | 200/200 | 199/199 | 50/50 | 2.182 s | 0.341 s |
| 500 | 1,000/1,000 | 999/999 | 250/250 | 5.783 s | 0.692 s |

Both runs had zero extra local import or template edges and unchanged edge sets after the edit. BM25 returned the matching guide section first for 3/3 exact directive names. One local Ollama call took 4.172 s with 2,080 input and 81 output tokens. The candidate built with that proposal passed 1/1 held-out template, both render states, seven negatives and repeat application. These are single local observations on synthetic projects and a small guide. They cannot establish production accuracy, general model quality or typical latency.

The release suite passed 111/111 checks. Across the three Angular scenarios (baseline, nested catalog and learned-rule group), rollback restored the original bytes in 3/3 runs. Both repeat runs made no further edits to migrated templates (2/2). The catalog rescan found zero remaining patterns. No incorrect approvals were observed among the four accepted file edits. The shared-reference case, broken binding and missing test command all stayed unapproved (3/3). These counts describe the fixtures only.

## Angular application migration roadmap

This roadmap covers upgrade planning and selected fixed-version migrations. The estimate assumes 30 hours per week for 18 weeks (540 hours), plus four contingency weeks. Each phase ends with a testable deliverable. Optional modernization requires separate selection.

### Phase 1 — Version detection and upgrade planning

**Weeks 1–2 · 60 hours.** Detect Angular core, CLI, TypeScript, Node.js and RxJS versions. Distinguish installed packages from lockfile and manifest evidence. Accept a target major, flag incompatible or outdated dependencies and generate an ordered plan using official Angular update tooling.

**Acceptance.** Show 16 → 17 → 18 → 19 → 20 with per-step prerequisites, commands and verification. Report missing or ambiguous versions and reject unsupported targets. Planning must leave project files unchanged.

Run `automigrate angular-plan ./my-project --target 20` from an activated checkout. The command prints JSON and never runs the suggested updates. Point it at one npm package root. Installed versions take precedence over the npm lockfile and exact manifest versions. A range alone cannot establish the Angular minor. Node comes from the current shell.

Review warnings before proceeding. Each step compares the original environment with the latest listed minor for that major in the [Angular compatibility table](https://angular.dev/reference/versions). Use a Node version compatible with both sides of each step. Coordinate TypeScript changes with the [Angular CLI update](https://angular.dev/cli/update), then build, test and rerun the planner before continuing. Check third-party peer dependencies and the [Angular update guide](https://angular.dev/update-guide) separately. Historical version ranges do not guarantee continued upstream support.

### Phase 2 — Template migration

**Weeks 3–5 · 90 hours.** Extend compiler-based edits to inline TypeScript templates and external HTML. Cover nested conditions, loops, switches, `ng-template`, `ng-container` and shared references. Preserve bindings, events, escaping and tracking functions.

**Acceptance.** Compile and render before-and-after fixtures, verify repeat runs produce no edits and route unsafe references to review.

In the checkout, use the existing `scan`, `dry-run`, `migrate` and `rollback` commands. Install the fixture dependencies first. TypeScript locates top-level classes decorated with a directly imported Angular `Component`, including import aliases and namespace imports. Angular parses literal `template` values in single quotes, double quotes or backticks. Reforge replaces only the literal, checks that the encoded string decodes to the expected HTML and reparses the TypeScript.

Dynamic template expressions, inline async conditions, uncertain references and unsupported bindings go to review. A single ambiguous component blocks automatic edits to its whole TypeScript file. Project scans check literal `templateUrl` references for multiple owners and flag fallback removal when a component file mentions view queries. Standalone `transform` lacks project-wide ownership information. Indirect decorators, computed metadata and inherited queries may escape detection. Learned control-flow rules still target external HTML only.

Run `python -m pytest tests/test_inline.py tests/angular_e2e.py` to exercise escaping, nested fallback scope, shared references, rendering, repeat runs and rollback.

### Phase 3 — TypeScript and standalone migration

**Weeks 6–8 · 90 hours.** Use TypeScript ASTs and dependency edges to convert eligible NgModule declarations, update imports and exports, migrate bootstrap code and remove redundant modules safely.

**Acceptance.** Build and test a multi-module application after conversion. Preserve providers and lazy routes, report unresolved dependencies and roll back related files together.

#### Try standalone conversion

Use a trusted Angular CLI application with `angular.json`, a single `src/` tree, installed Angular core and CLI 20.3.0, and noninteractive npm `build` and `test` scripts. Install the checkout's compiler dependencies as described above. Start from a clean working tree and confirm your application already builds and passes its tests.

```sh
automigrate scan ./my-project -m standalone_components --json-output
automigrate dry-run ./my-project -m standalone_components
automigrate migrate ./my-project -m standalone_components
automigrate report ./reports/RUN_ID
automigrate rollback ./my-project --run-dir ./reports/RUN_ID
```

Scan lists NgModules for review. **Both dry-run and migrate execute project code**, including the local Angular CLI and npm scripts. They use a temporary copy under `.reforge/` with access to the project's installed dependencies. This is not a security sandbox. Dry-run writes a JSON report and leaves the original application sources in place.

Reforge runs the [Angular standalone schematic](https://angular.dev/reference/migrations/standalone) to convert declarations, prune eligible modules and replace module bootstrap. If Angular reports an unknown element, Reforge can use template dependencies and TypeScript syntax trees to restore missing local child imports on converted components without an imports array. The build must then pass. Unresolved source dependencies, manual cleanup markers, new source files, failed builds or failing tests block publication. Unknown HTML selectors are reported and checked by the Angular build.

The report records the affected files, updates, deletions and checks. Only validated TypeScript changes under `src/` are applied together. Use the migration run directory for rollback. Check provider scope, lazy routes and application-specific behavior in your own tests. Multi-project layouts and library packaging are outside the verified scope.

Run `python -m pytest tests/test_standalone.py tests/angular_e2e.py -k standalone` to exercise the two-module fixture, including injected text and lazy navigation in jsdom, repeat execution, failure recovery and rollback.

### Phase 4 — Modern Angular features and APIs

**Weeks 9–12 · 120 hours.** Add version-gated conversions for inputs, outputs, view queries, constructor injection, selected signal state, standalone routing and HTTP providers. Check target API availability and behavioral constraints for each conversion.

**Acceptance.** Test bindings, events, query timing, provider scope, navigation and interceptors. Skip unsupported versions and send ambiguous behavior to review.

#### Try modern Angular APIs

This checkout adds the opt-in `modern_apis` migration. Use a trusted Angular CLI application with a single `src/` tree, Angular 20.3.0 and noninteractive npm build and test scripts. Use the repository setup above for the TypeScript bridge. Choose `standalone_components` first if the application still needs standalone bootstrapping.

```sh
automigrate scan ./my-project -m modern_apis --json-output
automigrate dry-run ./my-project -m modern_apis
automigrate migrate ./my-project -m modern_apis
automigrate report ./reports/RUN_ID
automigrate rollback ./my-project --run-dir ./reports/RUN_ID
```

Scan identifies candidates by syntax. Both dry-run and migrate check the installed versions and run local tooling and project scripts in a temporary copy. They share the original project's installed dependencies. Dry-run leaves the original source files intact. Migration publishes validated TypeScript and HTML changes together. Use the migration run ID for rollback.

| Supported pattern | Conversion |
|---|---|
| Eligible Angular inputs, outputs and queries | Angular's signals schematic updates declarations and references, including external templates |
| Eligible constructor injection | Angular's inject schematic converts dependencies to `inject()` |
| Untyped private numeric fields such as `#count = 0` | Convert standalone postfix increments or decrements to signal updates and supported return or argument reads to calls |
| Root `importProvidersFrom(RouterModule.forRoot(routes))` | Replace with `provideRouter(routes)` |
| Root `importProvidersFrom(HttpClientModule)` | Replace with `provideHttpClient(withInterceptorsFromDi())` to retain DI interceptors |

The provider conversions target individual entries in a literal providers array passed directly to a top-level `bootstrapApplication` call. Options, nested scopes, combined providers and complex state usage require review. The scanner recognizes direct, unaliased imports. Indirect configuration and wrappers may escape detection. Detected early queries and potentially asynchronous outputs block the group for review. Inspect `review`, `unresolved` and `impacts` in the JSON report. Unsupported versions stop before publication.

Run `python -m pytest tests/test_modern.py tests/angular_e2e.py -k modern` to check the safety rules and the Angular fixture. The fixture uses the standalone fixture's pinned npm dependencies. It exercises parent bindings, two button clicks, a view query at initialization, a component-scoped service, navigation and an intercepted HTTP request in jsdom.

### Phase 5 — Advanced automatic rule generation

**Weeks 13–15 · 90 hours.** Use official guides, codemods and paired TypeScript and HTML ASTs to learn additional versioned rules, including coordinated multi-file changes. Record evidence, preconditions and conflicts.

**Acceptance.** Test unseen positive and negative examples, compilation, repeat application and recovery. Reuse a human-approved version on a second project and keep failed rules inactive.

#### Learn and reuse a paired signal-input rule

The checkout supports a second learned rule family. It changes a string field such as `@Input() label = '';` to `readonly label = input('');` and changes its external template from `<p>{{ label }}</p>` to `<p>{{ label() }}</p>`. Use the checkout's baseline compiler fixture for validation and trusted Angular CLI 20.3.0 projects for generation and application.

```sh
npm ci --prefix fixtures/angular-baseline --ignore-scripts
automigrate rules generate --migration signal_inputs --project ./app-one
automigrate rules validate angular_signal_input --version 1
automigrate rules test angular_signal_input --version 1
automigrate rules inspect angular_signal_input --version 1
```

Generation runs Angular's [signal-input migration](https://angular.dev/reference/migrations/signal-inputs) on two temporary examples using the selected project's installed CLI. It requires no model. Reforge compares TypeScript syntax trees and Angular interpolations, infers the host scope and records hashes of the examples and its guide summary. The rule starts inactive. Testing compiles a separate component, renders two input values, tests negative cases and checks that a second pass makes no edits.

To supply your own examples instead, run `automigrate rules learn --migration signal_inputs --before ./before --after ./after`. Supply at least two matched pairs in both directories, such as `title.ts` with `title.html` and `label.ts` with `label.html`. Vary the field names. One common HTML tag restricts the rule to that tag. Different tags allow the supported host set. Training examples are parsed and stored locally. Use the returned rule ID and version below.

After reviewing the results, approve that version explicitly. Run these commands from the same directory to reuse its registry.

```sh
automigrate rules approve angular_signal_input --version 1
automigrate rules dry-run ./app-two
automigrate rules apply angular_signal_input --version 1 --project ./app-two
automigrate rollback ./app-two --run-dir ./reports/RUN_ID
automigrate rules disable angular_signal_input --version 1
```

The matcher accepts a single component with a direct `Component` and `Input` import, one plain string input and one exclusively owned external HTML file in the same directory under `src/`. The template must contain one supported plain element with a direct interpolation. Aliases, pipes, extra members and shared templates fall outside this rule. Preview shows structural matches. Application runs the schematic and project scripts in a temporary copy. If the schematic also edits unrelated files, misses part of a pair or changes other code, the group is rejected. Only verified pairs that pass the build and tests are published together. The JSON report records affected files, rule version and digest.

Run `python -m pytest tests/test_signal_rule.py tests/angular_e2e.py -k signal_rule` to check paired learning, conflict handling, failed groups, reuse on two Angular projects and rollback.

### Phase 6 — Real-world testing and release

**Weeks 16–18 · 90 hours.** Exercise supported upgrade paths on multiple real Angular applications. Compare builds, unit tests and browser behavior before and after migration. Measure performance, test failure recovery and improve reports.

**Acceptance.** Publish measured results, unsupported cases and a verified version matrix. Build the distribution and repeat the documented workflow from a clean installation.

#### Angular 0.3.0 release checks

The release candidate was installed from a wheel outside the source checkout on Windows x64. The initial run passed 139 tests in 352.43 seconds, including seven Angular integration scenarios. These cover external and inline templates, a nested catalog, standalone bootstrap, modern APIs, both learned rule families and recovery. The standalone and modern API scenarios use jsdom.

The separate [browser harness](tests/release/browser.py) compiled Angular's [Tour of Heroes](https://github.com/angular/angular/tree/16.2.12/aio/content/examples/toh-pt2) and [Hero Form](https://github.com/angular/angular/tree/16.2.12/aio/content/examples/forms) examples on five toolchains. It uses the same pinned source files with a small bootstrap harness. For Angular 19 and 20 the harness explicitly sets `standalone: false` on module declarations. The following [measurements](tests/release/results.json) are single runs in headless Chrome 159.0.8154.110. Times include compilation and browser assertions, excluding dependency installation.

| Angular | Node / TypeScript | Heroes | Form | Planned steps to 20 | Source migration tested |
|---|---|---:|---:|---:|---|
| 16.2.12 | 18.20.8 / 5.1.6 | 4.61 s | 4.12 s | 4 | No |
| 17.3.12 | 18.20.8 / 5.4.5 | 4.64 s | 4.50 s | 3 | No |
| 18.2.14 | 22.18.0 / 5.5.4 | 4.20 s | 4.45 s | 2 | No |
| 19.2.15 | 22.18.0 / 5.8.3 | 6.26 s | 5.34 s | 1 | No |
| 20.3.0 | 22.18.0 / 5.9.2 | 4.74 s | 5.09 s | 0 | Control flow in both apps |

All 10 builds, browser scenarios and plan checks passed. Chrome verified selection and renaming, required-field validation and form submission. On 20.3.0 the installed CLI migrated Heroes in 11.53 seconds and Form in 12.65 seconds, including project validation. Both matched their original browser snapshots, rescanned cleanly and rolled back byte-for-byte. Deliberate test failures kept both originals intact and sent both edits to review.

These are public tutorial applications with independent toolchains. No in-place dependency upgrades were executed. Production repositories, custom builders, multi-project workspaces and cross-browser compatibility remain unverified. Check the [Angular compatibility table](https://angular.dev/reference/versions) before choosing a runtime.

To reproduce on Windows x64, install the wheel in a fresh environment, install Chrome, use Node 22.18.0 and run from the source archive or checkout. Choose an empty work directory. The harness downloads and checks source hashes, installs npm dependencies and writes a separate results file. It uses locally installed Chrome through Playwright.

```powershell
python tests/release/browser.py "$env:TEMP/reforge-angular-matrix"
```

## Future Improvements

### High Priority

#### 1. Real Vector RAG with Reranking
The current RAG implementation loads the full docs file into the prompt (context stuffing). For large doc sets or when adding many migrations this won't scale. Possible future steps include
- Chunk docs into segments → embed with `sentence-transformers`
- Store in ChromaDB
- Retrieve top-k by similarity → re-rank with `BAAI/bge-reranker-v2-m3`
- Only inject the top-reranked chunks into the prompt

**Impact:** Better LLM accuracy on ambiguous transforms, lower token cost, scales to large doc sets.

#### 2. React Deterministic Rules
The React adapter needs candidate discovery. Common class-to-hooks patterns are mechanical enough for regex/AST rules:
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
`langsmith` is available through the evaluation extra but traces aren't emitted. Wiring this up would give:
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
