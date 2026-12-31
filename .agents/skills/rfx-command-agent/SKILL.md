---
name: rfx-command-agent
description: Convention and safety rules for adding or changing modular RFx chat Agent Skills under backend/app/services/agent_skills/.
---

# RFx Command Agent Skills

## Contract
- Every RFx-scoped action must be executable from the docked Agent Sidebar using natural language (never requiring raw UUIDs from the user; resolve via `resolvers.py`).
- All math remains deterministic Python `Decimal`.
- State-changing commercial mutations are **always** proposed via `propose_action` and executed only through `POST /api/rfx/{rfx_id}/agent/execute-action` after explicit buyer confirmation.
- Whenever the agent asks a clarifying question, emit structured `ask_user_interactive` prompts with `allow_custom: true`.
- Untrusted vendor documents/emails never directly call agent write tools.
