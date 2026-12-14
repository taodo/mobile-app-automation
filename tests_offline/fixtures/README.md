# Run fixtures

Excerpts of real runs on the reference apps, kept so the offline suite works without local `evidence/`.
Each folder keeps `run.json`, `summary.json`, the failed rows and the first row of each (test, action, locator) from
`steps.jsonl`, the app's own crash stacks, and the UI dumps cited by failed steps. No screenshots or tool logs. Demo
data only.

| Run | Used for |
| --- | --- |
| `20261213T1333378708004Z-replay`, `…1338510748561Z-replay` | history comparison, idempotency, crash and assertion signatures |
| `20261213T130635805971Z-exploratory`, `…1518053046740Z-exploratory` | exploratory runs do not break or contaminate analysis |
| `20261214T0100057257872Z-replay`, `…0132019329088Z-replay` | older banking assertion record shape (BANK-003) |

Do not regenerate them to make a test pass; they are recorded observations.
