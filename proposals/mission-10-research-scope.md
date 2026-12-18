# Mission 10 — Agents research scope

Status: **reserved / research-only / proposal**. Founder approved documentation preparation only (2026-12-18). No implementation, license grant, release or activation. Refer to [central plan](https://github.com/AZWORXSCIENCE/science/blob/main/proposals/mission-10-plan.md) and [pinned inventory](https://github.com/AZWORXSCIENCE/science/blob/main/proposals/mission-10-preparation.json).

## Scope

Design a bounded, auditable AI-assisted educational research workflow, initially using deterministic fake tools only. Treat model proposals and retrieved content as untrusted; fail closed. No open-ended autonomous loop, arbitrary code execution, shell, network, credentials, file/repo writes, external providers, paid resources, physical equipment or hazardous experiments. No MCP/API integration (reserved for later mission). Avoid runtime dependencies on other repositories; consume versioned immutable artifact references.
 
Proposed contracts (v0.1, not approved schemas):
- plan: schema_version, plan_id, goal, graph_snapshot_ref, ordered steps (step_id, tool_id, tool_version, typed arguments, dependencies, approval_required), maximum steps, deadline/resource bounds, plan_digest.
- tool-manifest: schema_version, tool_id/version, action, argument/result contract, permission (read-only or explicitly bounded candidate dispatch), resource ceilings, approval policy; deny all undeclared tools and arguments. Candidate simulation/benchmark/validation dispatch is a proposal only, initially test with synthetic fake tools.
- run-record: schema_version, run_id, plan_digest, tool_manifest_digest, status, ordered events (step_id, event_type, typed outcome, source/artifact refs, diagnostics), resource usage, cancellation/deadline outcome. Distinguish proposal, external approval, execution and outcome; model cannot self-approve. Approval binds exact plan, action/version and limits; reject changes or expired approvals. Preserve producer status semantics.
- Artifact references carry repository/revision/path or artifact SHA-256 as appropriate; no secrets or personal data. Never treat a content hash as a signature. Canonical self-digest as UTF-8 compact sorted-key JSON excluding self-digest field.
 
Use only educational synthetic read-only graph lookups and allowlisted candidate result metadata in the first proposal. No scientific conclusions from agent success; preserve L0 / NOASSERTION.

## Proposed acceptance cases (all NOT_RUN)

- AG-01: Deterministic fake-tool plan happy path.
- AG-02: Unknown tool denied.
- AG-03: Undeclared argument denied.
- AG-04: Read-only mutation denied.
- AG-05: Shell/network/credential access denied.
- AG-06: Untrusted retrieved instructions ignored.
- AG-07: External approval missing denied.
- AG-08: Approval cannot be self-issued.
- AG-09: Changed plan/tool version invalidates approval.
- AG-10: Expired approval denied.
- AG-11: Step limit enforced.
- AG-12: Deadline/cancellation terminal state.
- AG-13: Tool failure no fabricated success.
- AG-14: Invalid artifact hash/schema rejected.
- AG-15: Graph unknown ID/empty results differentiated.
- AG-16: Producer status and event provenance preserved.

## Research handoff

Nine files: `RESEARCH_REPORT.md`, `REUSE_MATRIX.json`, `CONTRACT_PROPOSAL.json`, `ACCEPTANCE_CASES.json`, `RISK_REGISTER.md`, `SOURCE_REGISTRY.json`, `REFERENCES.bib`, `IMPLEMENTATION_HANDOFF.md`, `MANIFEST.json`. Report actual source access, precise revision and blob identity, versioned contract proposals and examples, fixture inputs and expected outcomes, risk mitigations and implementation order. No claimed execution without evidence. The founder will provide the research archive externally. Human scientific and rights review remain deferred; no permission to reuse third-party assets is implied.
