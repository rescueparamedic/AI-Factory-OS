# Real AI Worker Runtime Policy

- Mock is deterministic, default, and network-free.
- Real providers require explicit selection and configuration; no silent fallback.
- Five workers persist redacted messages, events, and results.
- Runtime validation reuses Sprint Auto Runner and Approval Guardian.
- QA revisions default to one and are capped at three.
- A test that the Runtime saw fail by the end of QA starts a QA revision,
  whatever QA claims. Only the same test passing later settles it fully.
- The verification label comes from execution evidence, never from a claim.
- Generated sessions stay under ignored `data/runtime_sessions/`.
