# ADR 0001 · Record architecture decisions in `docs/adr/`

**Status:** accepted, 9 December 2026 (owner decision B6, [record](../implementation/OWNER_DECISIONS_2026-12-09.md)).

## Context

Architecture decisions were spread across `docs/architecture/`, the execution ledger and dated handoffs, so the reason
behind a structural choice was hard to find later.

## Decision

Each significant architectural decision gets a numbered file here, `NNNN-short-title.md`, with status, context,
decision, alternatives considered, consequences (security, dependencies, rollback) and the verification evidence.
`docs/architecture/` keeps the as-built descriptions; the ledger keeps dated execution state and links to the ADR.
An ADR is superseded by a later one, never rewritten.

## Consequences

Decisions that need owner approval still need it; an ADR records a decision, it does not grant one.
