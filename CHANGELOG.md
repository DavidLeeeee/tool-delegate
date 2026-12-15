# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/). Before 1.0, minor versions may contain breaking changes.

## [Unreleased]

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

[Unreleased]: https://github.com/DavidLeeeee/tool-delegate/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/DavidLeeeee/tool-delegate/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/DavidLeeeee/tool-delegate/releases/tag/v0.1.0
