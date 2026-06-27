# Survey Harness Rules

## Recognition Order

1. Use coordinate-based recognition as the default first pass.
2. If the ambiguous/error rate is 50% or higher, do not treat coordinate output as final.
3. In that case, use Codex visual review as fallback from `fallback_eye_review/pages/*.png`.
4. Enter fallback values in `manual_entry.csv`.

## Value Rules

- Single-response questions: one value only.
- Multi-response questions: use semicolon-separated values, for example `1;3;5`.
- Invalid answers must be written as `무효`.
- Do not use `?`, blank, or ad hoc text for invalid answers.

## Current Codex Social Form Rule

- Q08 is multi-response.
- Q07 is single-response; if multiple answers are checked, record `무효`.
