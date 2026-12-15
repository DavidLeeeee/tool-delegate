# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/). Before 1.0, minor versions may contain breaking changes.

## [Unreleased]

## [1.0.0rc1] - 2026-12-15

Release candidate for 1.0.0 (install with `pip install --pre`).

### Security

- A chain set in code replaced the chain that came with the caller (`principal.attrs["delegation"]`),
  so code could widen what the caller was given. Both now apply: the caller's steps first, then the
  steps from `delegate()`; every step must hold the tool.
- The gate did not read `principal.via`: without a chain object, an agent's ceiling and
  `unknown_agents = "deny"` were not applied and the gate abstained, so other gates decided with
  the user's full rights. Every agent in `via` is now checked.
- A chain whose agents differ from `via` is denied (`delegation_mismatch`): a sub-agent could
  present a wider agent's step.
- An empty `delegation` list in the caller's attrs abstained (whole user rights); it is now denied
  (`delegation_invalid`).

### Changed

- Patterns are compiled once per step instead of on every check.
- Docs: a chain does not follow into plain threads (it never did; the docstring said it did).

### Stability

From 1.0.0 this package follows Semantic Versioning; see "Stability" in the README. SECURITY.md: the previous minor release also gets security fixes for six months; deprecation and Python support rules are written down. Reason codes are part of the API.

## [0.1.1] - 2026-12-15

### Changed

- `Delegation` keeps its chain in one module-level ContextVar instead of creating one per instance.

## [0.1.0] - 2026-12-14

### Added

- `Delegation`: `with delegate(agent, tools=[...])` chains, effective tools = intersection of every step,
  `max_depth`, optional per-agent ceilings and `unknown_agents`.
- Gate contract for tooljigi (`[delegate]` section): hides and denies tools the chain does not hold; reads a
  chain from `principal.attrs["delegation"]` when none is set in code.
- `chain()`, `agents()` (for `Principal.via` and audit logs), `allowed()`, `denial()`, `filter()` and the
  `@guard` decorator.

[Unreleased]: https://github.com/DavidLeeeee/tool-delegate/compare/v1.0.0rc1...HEAD
[1.0.0rc1]: https://github.com/DavidLeeeee/tool-delegate/compare/v0.1.1...v1.0.0rc1
[0.1.1]: https://github.com/DavidLeeeee/tool-delegate/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/DavidLeeeee/tool-delegate/releases/tag/v0.1.0
