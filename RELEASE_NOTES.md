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
