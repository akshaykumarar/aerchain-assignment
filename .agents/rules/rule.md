---
trigger: always_on
---

# Project rules: SaaS conversion of pdgenerator

- Stack: Python/Flask, Postgres (SQL migrations in migrations/), ReportLab, existing repository abstraction in src/core.
- Identity model on every owned row: actor_type (user|guest|system), user_id, guest_id, org_id, team_id.
- Smallest change that satisfies the task. No refactors, renames, reformatting or new dependencies unless the task says so.
- Do not scan the repo. Open only files named in the task; use grep for anything else.
- Before coding, output a plan (max 12 lines: files to touch, new files, risks) and wait for "go".
- Limits per task: at most 6 modified files and about 300 changed lines unless told otherwise.
- Keep `python run.py` and existing API responses backward compatible unless the task says otherwise.
- Never log secrets, tokens or full prompts. Never hardcode keys. All config via env.
- When done: run tests, then append at most 8 lines to docs/PROGRESS.md (what changed, new env vars, open issues). No code in it.
- When done: run tests, then add changes done in simple bullets under [Unreleased] in CHANGELOG.md (Added/Changed/Fixed/Security). No code in it.
- Read docs/AI_CONTEXT.md before starting any task. If your change makes it, ARCHITECTURE.md or README.md untrue, update the affected section in the same change.
- Docs describe the system as it is. No history words (new, now, previously, phase N, v8.x) in README, ARCHITECTURE or AI_CONTEXT.
