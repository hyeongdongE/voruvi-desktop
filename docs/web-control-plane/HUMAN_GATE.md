# Authenticated Human Gate

The Web Human Gate is a narrow adapter over existing Company approval semantics.
It does not transition a Project, bypass a Gate, or invent a review/rework state.

## Actionable signal

An approval is shown only when all of the following are true:

1. the configured canonical Project exists and is in the recorded `from_state`;
2. a persisted failed `gate_result` exists for that exact transition;
3. `company.gates.approval_subject(from_state, to_state)` identifies an existing
   canonical approval subject; and
4. no current approved row satisfies that subject.

The browser cannot choose an arbitrary Project, subject, actor, or
`decided_by`. It receives the pending subject and optimistic revision from the
server-side configured scope. A rejection remains a human-attention signal; it
does not become a Project lifecycle state.

## Commands

- `approved` requires `company.project.approve`.
- `rejected` requires `company.project.reject`.
- `request_rework` is not exposed because it is not a current canonical
  `company.approvals` decision. Adding it would be a separate Company
  architecture change.

The server invokes `company.lifecycle.approve` with
`human-principal:<principal_id>` derived from the authenticated operator
session. Client identity fields are rejected. The existing Company approval row
is the canonical human decision. The separate Web command receipt proves HTTP
authentication, scope, expected revision, and at-most-once delivery; it does not
replace Company Authority or Gate receipts.

## After a decision

The Company watermark changes, the existing SSE invalidation fires, and the
browser fetches fresh Snapshot, Organization and Office projections. The Human
Gate command itself never calls `advance`; the existing sanctioned lifecycle
path must independently re-evaluate the Gate and perform any allowed transition.

Human Governance remains a human-only boundary with zero AI employees. No
manager, CEO, approver agent, provider call, shell command, or direct database
mutation is created by this surface.
