# Security policy

tool-delegate limits what agents may do: a bug that gives an agent a tool its chain does not hold is a security vulnerability.

## Reporting a vulnerability

Please **do not open a public issue**. Use GitHub's private reporting instead:
**Security → Report a vulnerability** on this repository.

Include, if you can: the tool-delegate version and Python version, the configuration involved, code that
reproduces the problem, and what you expected.

You will get a first answer within 7 days. Fixes are released as a patch version of the latest minor
release, with a GitHub Security Advisory (and a CVE when appropriate). Reporters are credited unless they
ask not to be.

## Supported versions

Only the latest minor release receives security fixes.

## Scope

In scope: a tool allowed although a step or a ceiling does not hold it; a chain deeper than `max_depth`; a chain leaking into code outside its `delegate()` block.

Out of scope (documented limitations): delegation across processes (planned); code that calls tools without going through the gate or `@guard`.
