# DigiBatt D3.4 integration evidence

This directory contains selected artefacts from successful end-to-end
DigiBatt D3.4 integration runs.

## Dependency revisions

The runs used clean, unmodified upstream checkouts of:

- BDAT 0.28.0
  - Commit: `8fe5277e61d7128d7ca920effb05e1cc20ca2ba5`

- COLD 0.1.0
  - Commit: `0e7a4b5e107531d949c3eaa0cd8b9027e601b2bf`


## pinned_dependency_verification

This run was performed in a newly created virtual environment using fresh
checkouts of the pinned upstream BDAT and COLD commits.

The retained evidence files contain the original run identifier `upstream_unpatched_20260804T141449Z`. This identifier is preserved because it formed part of the completed verification record.

The run completed:

1. Battfeed simulator acquisition
2. Battery Data Format generation
3. BDAT structuring
4. Parameter loading
5. PyBaMM forward simulation
6. Sensitivity analysis
7. Design-of-experiments processing
8. JSON test-request generation and validation
9. COLD semantic-record generation
10. Battwin digital-twin envelope generation
11. Manifest and provenance generation

## release_dependency_test

This run repeated the complete integration workflow after the dependency
packaging and installation procedure had been tested.

## Path sanitization

Absolute local filesystem paths have been replaced with
`<D3_4_PROJECT_ROOT>` in the committed evidence copies.

Complete generated output directories are not committed. Only compact
manifests, summaries, validated interface artefacts and semantic records are
retained here.
