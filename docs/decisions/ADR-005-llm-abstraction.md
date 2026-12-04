# ADR-005: Model-Agnostic LLM Abstraction

- **Status**: `PROPOSED`
- **Date**: 2026-12-04

## Context
Tying S5 to a single LLM vendor SDK complicates testing and enterprise deployment.

## Decision
Define an internal `LLMProvider` protocol supporting structured JSON schema outputs, with a deterministic `MockLLMProvider` for CI/testing and pluggable real providers.

## Consequences
- CI runs deterministically without external API keys or network calls.
