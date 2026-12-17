# Validation

Current scope: inputs-only release 2.0.0. No dashboard or custom visualization dependency is included.

## Installable archive

- Artifact: `dist/TA-solarwinds-orion-2.0.0.tar.gz`
- SHA-256: `a4b24fa405104559ab8b90ccaaa02f2d1fea1089fe10d54b27861c5a12128fc1`
- App ID: `TA-solarwinds-orion`
- Display name: Solarwinds Orion Add-on for Splunk

The archive is built from the WSL development workspace. The Git checkout's README uses a portable repository path; shipped executable source/configuration matches the source snapshot copied into this repository.

## Local AppInspect

Inspected on 17 December 2026 using Splunk AppInspect 4.3.1 in precert mode. The final README update was repackaged and inspected without rerunning collector tests because executable source was unchanged.

- 133 successful checks
- 0 failures, 0 errors and 0 future failures
- 11 warnings, 108 not applicable and 0 skipped

Full saved report: [validation/appinspect.json](validation/appinspect.json). No check groups were excluded; trusted-library updates were skipped. This is local validation, not official Splunk Cloud approval.

The inputs-only rollback passed all 16 collector regression tests. Previous validation also exercised Python 3.9 and 3.13 bundled with the local Splunk installation, and all three modular-input schemes under both interpreters. See `tests/` and `scripts/verify_native.py`.

## Remaining limits

Warnings include generated UCC frontend/template deprecations, SDK 2.1.1, bundled framework libraries and configuration distribution. SDK 2.1.1 is retained for Python 3.9 compatibility; newer SDK releases require Python 3.13. Review the saved report and test on the target Splunk version.

Live SolarWinds credentials, endpoint settings, collected records and local input configuration are not included. Validate account setup, TLS/proxy connectivity, all selected SWIS entities, scheduled collection, timestamps and checkpoint continuity in the deployment environment. File checkpoints belong to a single collector and do not coordinate HA.
