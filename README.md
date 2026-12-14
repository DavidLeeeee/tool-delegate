# tool-delegate

**Least privilege for multi-agent systems.** An agent does not carry its user's full permissions: it holds only the tools it was delegated, and a sub-agent never more than its parent. Zero runtime dependencies.

[![PyPI](https://img.shields.io/pypi/v/tool-delegate)](https://pypi.org/project/tool-delegate/)
[![Python](https://img.shields.io/pypi/pyversions/tool-delegate)](https://pypi.org/project/tool-delegate/)
![Dependencies: 0](https://img.shields.io/badge/dependencies-0-brightgreen)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

```bash
pip install tool-delegate
```

Part of the [tooljigi](https://github.com/DavidLeeeee/tooljigi) family; works on its own.

## The idea in one picture

```text
alice (admin: every tool)
  └─ researcher        delegated: search, fetch, get_*
       └─ summarizer   delegated: search, delete_user
                       effective: search            ← intersection: cannot widen
```

## Quick start

```python
from tool_delegate import Delegation, DelegationDenied

delegation = Delegation(max_depth=3)

@delegation.guard
def delete_user(user_id: str) -> None: ...

with delegation.delegate("researcher", tools=["search", "fetch", "get_*"], reason="weekly report"):
    with delegation.delegate("summarizer", tools=["search", "delete_user"]):
        delegation.allowed("search")        # True
        delete_user("7")                    # DelegationDenied: delegation_scope:researcher
        delegation.agents()                 # ("researcher", "summarizer"): the chain, for logs
```

Outside any `delegate(...)` block nothing is restricted: the user acts directly and your permission checks (for example tool-rbac) decide. Asyncio tasks started inside a block inherit its chain; plain threads do not.

## Rules

- **Intersection:** a tool is allowed only if **every** step in the chain holds it.
- **Depth:** a chain longer than `max_depth` (default 3) cannot be created.
- **Ceilings (optional):** `agents={"researcher": ["search", "get_*"]}` caps an agent whatever a step grants it. With ceilings set, agents not listed are denied (`unknown_agents="deny"`, the default).

| Denial reason | Meaning |
| --- | --- |
| `delegation_scope:<agent>` | that step did not delegate the tool |
| `delegation_ceiling:<agent>` | the agent's ceiling does not include the tool |
| `delegation_unknown_agent:<agent>` | ceilings are configured and this agent has none |
| `delegation_too_deep` | the chain is longer than `max_depth` |
| `delegation_invalid` | a chain given as data is malformed |

## With tooljigi

```toml
# tooljigi.toml
[delegate]
max_depth = 3

[delegate.agents]
researcher = ["search", "fetch", "get_*"]
summarizer = ["search"]
```

```python
import tomllib
from tooljigi import Jigi
from tool_delegate import Delegation

with open("tooljigi.toml", "rb") as f:
    delegation = Delegation.from_config(tomllib.load(f)["delegate"])   # you need the instance to delegate
jigi = Jigi.from_file("tooljigi.toml", gates=[rbac, delegation])

with jigi.context(user), delegation.delegate("researcher", tools=["search", "fetch"]):
    agent.run(...)                                          # tools are hidden and blocked by the chain
```

The gate hides tools the chain does not hold (list phase) and denies them (call phase). If your app builds the caller per request, put the chain in the principal instead: `{"id": "alice", "via": ["researcher"], "attrs": {"delegation": [{"agent": "researcher", "tools": ["search"]}]}}`.

## Not in v1

OAuth 2.0 Token Exchange, signed delegation tokens across processes, and step-up authentication are planned for a later version. v1 enforces delegation inside one process.

OWASP Top 10 for Agentic Applications: **ASI03** (identity and privilege abuse: agents inheriting too many rights) and **ASI07** (insecure inter-agent communication: what a sub-agent may do).

## License

[Apache-2.0](LICENSE)
