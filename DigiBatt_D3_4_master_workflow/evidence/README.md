# DigiBatt D3.4 integration evidence

This directory contains selected artefacts from successful end-to-end
DigiBatt D3.4 integration runs.

## Dependency revisions

The runs were made on GitHub on 15 December 2026 by
`.github/workflows/d34-workflow.yml`, with Python 3.12.11 and a clean,
unmodified upstream checkout of:

- BDAT 0.28.0
  - Commit: `8fe5277e61d7128d7ca920effb05e1cc20ca2ba5`

All other packages, including BattINFO 0.8.2, were installed from PyPI with the
versions in `requirements.txt`.

## pinned_dependency_verification

This run was performed in a newly created virtual environment using a fresh
checkout of the pinned upstream BDAT commit
(`scripts/verify_pinned_dependencies.sh`).

The run identifier is `pinned_dependency_verification_20261215T211600Z`.

The run completed:

1. Battfeed simulator acquisition
2. Battery Data Format generation
3. BDAT structuring
4. Parameter loading
5. PyBaMM forward simulation
6. Sensitivity analysis
7. Design-of-experiments processing
8. JSON test-request generation and validation
9. BattINFO record generation
10. Battwin digital-twin envelope generation
11. Manifest and provenance generation

## release_dependency_test

This run repeated the complete integration workflow in an environment made with
`setup_environment.sh`.

## Path sanitization

Absolute local filesystem paths have been replaced with
`<D3_4_PROJECT_ROOT>` in the committed evidence copies.

Complete generated output directories are not committed. Only compact
manifests, summaries, validated interface artefacts and semantic records are
retained here.
