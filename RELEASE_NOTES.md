# Unreleased — Production readiness

**v1.0 remains blocked.** The [production scan](tests/release/readiness.json) covers 32 repositories and 29,032 files. All 47 exact-output checks passed and 350 previews were stable on replay. Another 339 files need review. The [candidate audit](tests/release/candidate-audit.json) screened 40 additional repositories. None has been approved for independent scoring. Verified coverage is unknown. Controlled Docker checks passed locally for all four frameworks, including Angular 16–20 with checkpoint recovery. Independent application validation remains open. See the [release decision](README.md#phase-6-release-decision-and-blockers).

On Windows, 286 tests passed with browser, Docker and offline upgrade checks enabled. The focused release suite then passed 14 tests, including two new coverage boundary cases. The [Phase 5 GitHub Actions run](https://github.com/Mihir205/Reforge/actions/runs/52964689630) passed packaging, isolation, regression and all eight browser jobs. Angular Forms resumed from 16 after an injected failure, rolled back to 19 and reproduced the browser result at 20.

The [Preact 8 to 10](tests/release/examples/preact-report.json) and [Vue 2.6 to 3](tests/release/examples/vue-shared-report.json) samples now pass with real npm installs, shared-module changes, browser checks and rollback. Staged upgrades remove obsolete compatibility packages before switching framework versions to avoid peer dependency conflicts.

The 0.4.0 wheel installed in a clean virtual environment and passed dependency, framework listing and Angular inspection checks. The release workflow can stage a draft after the readiness checks pass. No v1.0 package has been published.

## Historical real-world validation

The [Phase 6 benchmark](README.md#phase-6-real-world-release-validation) covers 16,995 files in 21 repositories. It previews Angular templates in batches and checks source imports for React, Vue and Preact. All 327 changed files stayed stable on replay and 30 matched independent expected text. Another 323 matching files require review.

**Release candidate blocked.** Only Angular produced held-out edits. Those projects still need build, browser and rollback evidence. The full scan measures source changes and cannot establish production migration accuracy. The new release check exits unsuccessfully with `--require-release` while these gaps remain.

The Angular demo compiler warned about unused `NgIf` imports after template conversion. The demos passed browser checks. Review component imports after applying a template edit.

# Earlier milestone — Automatic rule coverage

Reforge now learns Angular conditional aliases and grouped import moves. Approved TypeScript moves can be reviewed and applied across files with rollback. An optional local model can propose a combined import rule from overlapping examples. Recovered rules require review.

The [release checks](README.md#phase-6-release-validation) passed all eight corrected cases. The historical React example still asks for an unsupported export and remains blocked. Only two of 131 upstream files containing the selected patterns changed. Broader template matching, mixed imports and CommonJS remain open work.

# Reforge 0.4.0 — Angular dependency upgrades

The new [upgrade command](README.md#automatic-angular-upgrades) stages npm projects from Angular 16 through 20. Each stage runs the application's build and test scripts. Review the final copy before adopting changes. Recovery uses retained copies and checked project fingerprints.

The release checks cover tutorial applications. Registry selection for Material, CDK and NgRx is separate from full application validation. This release is intended for trusted, single-application npm workspaces.

| Example | Angular 16 baseline through 20 | Chrome | Recovery |
| --- | --- | --- | --- |
| Tour of Heroes | 139.08 s | Same selection and rename results at all five versions | Normal run |
| Forms | 150.30 s | Same validation and submission results at all five versions | Failed at 17, resumed, rolled back from 20 to 19 and upgraded again |

Times sum successful stages through the first completed upgrade, excluding the injected failure and rollback exercise. Each stage ran ngc and a Chrome interaction test. Both examples converted one template at 20. The repeat Forms upgrade produced the same project fingerprint.

# Reforge 0.3.0 — Angular migration release candidate

This candidate adds Angular 16–20 upgrade planning, inline template edits, staged standalone conversion, modern API conversions and approved TypeScript/HTML signal-input rules. The report command shows blocked runs, validation checks, review locations and rule versions.

Use [the installation guide](README.md#install-and-run) and [verified matrix](README.md#angular-030-release-checks). Source migrations target Angular 20.3.0. Standalone and modern API dry runs execute project tooling in a temporary workspace, so use trusted projects. Automatic dependency upgrades and production-scale validation remain open.

# Reforge 0.2.0 — Project analysis and reviewed rules

This release candidate adds incremental project indexing, dependency and impact queries, version-filtered retrieval, rule learning and optional local Ollama proposals. Use `automigrate rules dry-run PROJECT` to inspect coverage. Execution requires explicit version approval and records affected files, rule provenance and reversible backups.

Learned rules currently cover single-owner external templates with one simple Angular 20.3.0 conditional. The React Router example exercises a standalone source transformation only. The [evaluation](README.md#local-evaluation) describes synthetic workloads and limitations. Use the updated [installation instructions](README.md#from-the-wheel) for compiler and rendering dependencies.

# Reforge 0.1.0 — Angular control-flow preview

The first release targets external HTML templates in Angular 20.3.0 applications. It migrates supported conditional, loop and switch directives, preserves uncertain templates for review and records reversible edits per run.

## Installation and compatibility

- Use Python 3.11 or later, Node.js and npm. The reference setup uses Windows, Python 3.11, Node 22.18.0, npm 10.9.3 and TypeScript 5.9.2.
- The wheel includes the Angular compiler bridge and migration guides. Install `@angular/compiler@20.3.0` separately and point `REFORGE_ANGULAR_ROOT` to its npm project directory. See the [quick start](README.md#install-and-run).
- The optional Ollama workflow sends ambiguous async-pipe templates to the configured server. Review all model-generated edits manually.
- The default installation excludes experimental retrieval and evaluation tools. Install the `evaluation` extra for Ragas and LangSmith.

## Verification and limits

The release suite passed 89 tests across Python, a flat Angular fixture and a nested catalog application. The Angular fixtures use strict template compilation and server-side rendering through npm test scripts. Checks cover repeat runs, partial approval, deliberate build failure, skipped tests and rollback.

The verified scope excludes inline templates, framework version upgrades, Angular CLI browser test runners, cross-file reference resolution, React migrations and standalone conversion. Review template references queried from TypeScript before applying a migration. A passing score reflects the checks actually run, including the project's own test coverage.

## Recovery

Read the run's `report.json` and review tickets before accepting results. Use `automigrate rollback PROJECT --run-dir RUN_DIRECTORY` to restore approved edits. Rollback refuses to overwrite subsequent edits. Legacy loose backup files are outside run-based rollback.
