# Fictitious fixtures

No real conversations, only invented data.

- `scenarios.json` holds domain cases (in pt-BR) that tests are built from. They are seeds, not canonical events ready for ingestion.
  - `chat_kind` other than `direct` checks that the case is rejected before it is stored.
  - `authorized=false` checks consent handling.
  - The cases cover variations in time, context, direction, contacts, prompt injection, duplication and ambiguity.
- `mindlist-import.csv` shows the proposed CSV import format. It is not a proven native export.

Never enable fixture mode in production. The API refuses to boot if you try.
