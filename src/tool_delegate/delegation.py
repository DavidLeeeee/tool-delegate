"""Delegation: an agent only holds what it was delegated, and never more than the step before it."""

from __future__ import annotations

import functools
import inspect
import itertools
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Generic, Literal, TypeVar, cast

# One module-level ContextVar for every instance (the Python docs advise against creating
# them per instance: a context keeps each one alive). Each instance owns one key in it.
_SLOTS: ContextVar[Mapping[int, Any]] = ContextVar("tool_delegate_slots", default=MappingProxyType({}))
_SLOT_KEYS = itertools.count()
_V = TypeVar("_V")


class _Slot(Generic[_V]):
    """A per-instance value in the current context, with the ``ContextVar`` interface."""

    __slots__ = ("_default", "_key")

    def __init__(self, default: _V) -> None:
        self._key = next(_SLOT_KEYS)
        self._default = default

    def get(self) -> _V:
        return cast(_V, _SLOTS.get().get(self._key, self._default))

    def set(self, value: _V) -> Token[Mapping[int, Any]]:
        return _SLOTS.set(MappingProxyType({**_SLOTS.get(), self._key: value}))

    def reset(self, token: Token[Mapping[int, Any]]) -> None:
        _SLOTS.reset(token)


F = TypeVar("F", bound=Callable[..., Any])
_AGENT = re.compile(r"[A-Za-z0-9_.:@/-]{1,128}")
_SECTION_KEYS = frozenset({"max_depth", "agents", "unknown_agents"})
Unknown = Literal["deny", "allow"]


def _tool_name(tool: object) -> str:
    if isinstance(tool, str):
        return tool
    value = tool.get("name") if isinstance(tool, Mapping) else getattr(tool, "name", None)
    return value if isinstance(value, str) else ""


class DelegationError(ValueError):
    """A delegation step is malformed or the chain is too deep."""


class DelegationDenied(Exception):
    """Raised by :meth:`Delegation.guard` when the current chain does not hold the tool."""

    def __init__(self, tool: str, reason: str) -> None:
        super().__init__(f"{tool}: {reason}")
        self.tool = tool
        self.reason = reason


def _deny(reason: str) -> dict[str, str]:
    return {"verdict": "deny", "reason": reason}


def _patterns(where: str, value: object) -> tuple[str, ...]:
    if isinstance(value, str) or not isinstance(value, Iterable):
        raise DelegationError(f"{where} must be a list of tool names or patterns")
    items = tuple(value)
    if not all(isinstance(p, str) and p for p in items):
        raise DelegationError(f"{where} must contain non-empty strings")
    return cast(tuple[str, ...], items)


def _compile(patterns: Iterable[str]) -> re.Pattern[str]:
    parts = ["".join(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in p) for p in patterns]
    return re.compile("|".join(f"(?:{p})" for p in parts) if parts else "(?!)")


@dataclass(frozen=True, slots=True)
class Step:
    """One link in the chain: ``agent`` may use ``tools`` (names or ``*`` / ``?`` patterns)."""

    agent: str
    tools: tuple[str, ...]
    reason: str | None = None
    _regex: re.Pattern[str] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_regex", _compile(self.tools))

    @classmethod
    def of(cls, agent: object, tools: object, reason: object = None) -> Step:
        if not isinstance(agent, str) or not _AGENT.fullmatch(agent):
            raise DelegationError(f"agent id must be 1-128 characters of A-Z a-z 0-9 _ . : @ / -, got {agent!r}")
        if reason is not None and not isinstance(reason, str):
            raise DelegationError("reason must be a string")
        return cls(agent, _patterns(f"tools of {agent!r}", tools), reason)

    def holds(self, tool: str) -> bool:
        return self._regex.fullmatch(tool) is not None


class Delegation:
    """Records who delegated what to which agent, and enforces it.

    ``with delegation.delegate("researcher", tools=["search", "get_*"]):`` adds a step to the
    chain for everything inside. asyncio tasks started inside inherit it; a plain thread does
    **not** (Python context variables are not copied into threads), so run thread work with
    ``contextvars.copy_context().run(...)`` or pass the chain with the caller
    (``principal.attrs["delegation"]``). A tool is
    allowed only if **every** step holds it: the effective tools are the intersection, so a
    sub-agent can never get more than its parent. Optional per-agent ceilings (``agents``) cap
    an agent whatever a step grants it.

    With no delegation in effect the gate abstains: the caller acts directly and other gates
    (tool-rbac) decide. A chain can also arrive with the caller (``principal.attrs["delegation"]``,
    set by the service that started the agent); it comes first, and steps added in code with
    :meth:`delegate` follow it, so code can only narrow what the caller was given.

    ``agents`` (ceilings) also defines the known agents: with ``unknown_agents="deny"`` a step
    for an agent not listed there is denied. Without ``agents`` every agent id is accepted.

    As a gate it also reads ``principal.via`` (the agents acting for the user, outermost first):
    every agent there must be known and its ceiling must hold the tool, even when no chain was
    passed; and when both are given, the chain's agents must be exactly ``via``.
    """

    name = "delegate"
    config_section = "delegate"

    def __init__(
        self,
        *,
        max_depth: int = 3,
        agents: Mapping[str, Iterable[str]] | None = None,
        unknown_agents: Unknown = "deny",
    ) -> None:
        if isinstance(max_depth, bool) or not isinstance(max_depth, int) or max_depth < 1:
            raise DelegationError("max_depth must be a whole number >= 1")
        if unknown_agents not in ("deny", "allow"):
            raise DelegationError("unknown_agents must be 'deny' or 'allow'")
        self.max_depth = max_depth
        self.unknown_agents: Unknown = unknown_agents
        self._ceilings = {name: _compile(_patterns(f"agents.{name}", tools)) for name, tools in (agents or {}).items()}
        self._chain: _Slot[tuple[Step, ...]] = _Slot(())

    @classmethod
    def from_config(cls, section: Mapping[str, Any]) -> Delegation:
        """``[delegate]``: ``max_depth``, ``unknown_agents``, and ``[delegate.agents]`` ceilings."""
        unknown = sorted(set(section) - _SECTION_KEYS)
        if unknown:
            raise DelegationError(f"[delegate]: unknown key(s) {unknown}; known: {sorted(_SECTION_KEYS)}")
        agents = section.get("agents", {})
        if not isinstance(agents, Mapping):
            raise DelegationError("[delegate.agents] must be a table of agent = [tools]")
        return cls(
            max_depth=section.get("max_depth", 3),
            agents=agents,
            unknown_agents=section.get("unknown_agents", "deny"),
        )

    # ---------------------------------------------------------------- chain

    @contextmanager
    def delegate(self, agent: str, tools: Iterable[str], *, reason: str | None = None) -> Iterator[tuple[Step, ...]]:
        """Delegate ``tools`` to ``agent`` for the code inside. Nesting adds steps."""
        chain = (*self._chain.get(), Step.of(agent, tools, reason))
        if len(chain) > self.max_depth:
            raise DelegationError(
                f"delegation chain deeper than {self.max_depth}: {' > '.join(s.agent for s in chain)}"
            )
        token = self._chain.set(chain)
        try:
            yield chain
        finally:
            self._chain.reset(token)

    def chain(self) -> tuple[Step, ...]:
        """The steps in effect here, outermost first."""
        return self._chain.get()

    def agents(self) -> tuple[str, ...]:
        """Agent ids of the current chain, outermost first (tooljigi's ``Principal.via``)."""
        return tuple(step.agent for step in self._chain.get())

    @staticmethod
    def chain_from(value: object) -> tuple[Step, ...]:
        """Read a chain given as data: ``[{"agent": "researcher", "tools": ["search"]}, ...]``."""
        if isinstance(value, str) or not isinstance(value, Iterable):
            raise DelegationError("a delegation chain must be a list of {agent, tools}")
        steps = []
        for item in value:
            if not isinstance(item, Mapping):
                raise DelegationError("each delegation step must be a mapping with agent and tools")
            steps.append(Step.of(item.get("agent"), item.get("tools"), item.get("reason")))
        return tuple(steps)

    def denial(self, tool: str, chain: Iterable[Step] | None = None) -> str | None:
        """Why the chain does not hold ``tool``, or None if every step (and ceiling) holds it."""
        steps = tuple(self._chain.get() if chain is None else chain)
        if len(steps) > self.max_depth:
            return "delegation_too_deep"
        for step in steps:
            reason = self._agent_denial(step.agent, tool)
            if reason is not None and reason.startswith("delegation_unknown_agent"):
                return reason
            if not step.holds(tool):
                return f"delegation_scope:{step.agent}"
            if reason is not None:
                return reason
        return None

    def _agent_denial(self, agent: str, tool: str) -> str | None:
        """Ceiling and known-agent rules for one agent, whatever any step grants it."""
        ceiling = self._ceilings.get(agent)
        if ceiling is None:
            if self._ceilings and self.unknown_agents == "deny":
                return f"delegation_unknown_agent:{agent}"
            return None
        if not ceiling.fullmatch(tool):
            return f"delegation_ceiling:{agent}"
        return None

    def allowed(self, tool: str, chain: Iterable[Step] | None = None) -> bool:
        return self.denial(tool, chain) is None

    # ---------------------------------------------------------------- gate

    def check(self, ctx: Any) -> dict[str, str] | None:
        """Gate contract: hide and deny tools the delegation does not hold.

        The chain is ``ctx.principal.attrs["delegation"]`` (from the caller) followed by the steps
        of :meth:`delegate` (from code): every step must hold the tool. ``ctx.principal.via``
        (the acting agents) is checked against the ceilings even without a chain, and must match
        the chain's agents when both are given. With neither a chain nor ``via`` the gate
        abstains: the caller acts directly and other gates decide.
        """
        principal = getattr(ctx, "principal", None)
        tool = str(getattr(ctx, "tool", ""))
        attrs = getattr(principal, "attrs", None)
        given: tuple[Step, ...] = ()
        if isinstance(attrs, Mapping) and "delegation" in attrs:
            try:
                given = self.chain_from(attrs["delegation"])
            except DelegationError:
                return _deny("delegation_invalid")
            if not given:  # a delegation that names no step grants nothing
                return _deny("delegation_invalid")
        via = getattr(principal, "via", None) or ()
        if isinstance(via, str) or not all(isinstance(agent, str) for agent in via):
            return _deny("delegation_invalid")
        via = tuple(via)
        chain = (*given, *self._chain.get())
        if via:
            if len(via) > self.max_depth:
                return _deny("delegation_too_deep")
            if chain and tuple(step.agent for step in chain) != via:
                return _deny("delegation_mismatch")
            for agent in via:
                reason = self._agent_denial(agent, tool)
                if reason is not None:
                    return _deny(reason)
        if not chain:
            return None
        reason = self.denial(tool, chain)
        return _deny(reason) if reason else None

    # ---------------------------------------------------------- standalone

    def filter(self, tools: Iterable[Any], *, name: Callable[[Any], str] | None = None) -> list[Any]:
        """Keep the tools the current chain holds (all of them without a chain)."""
        get = name or _tool_name
        return [t for t in tools if self.allowed(get(t))]

    def guard(self, func: F | None = None, /, *, name: str | None = None) -> Any:
        """Decorator: run only if the current chain holds the tool; raise :class:`DelegationDenied`."""
        if func is None:
            return lambda f: self._wrap(f, name)
        return self._wrap(func, name)

    def _wrap(self, func: F, name: str | None) -> F:
        tool = name if name is not None else getattr(func, "__name__", None)
        if not isinstance(tool, str) or not tool:
            raise ValueError("cannot tell the tool name; pass name=")

        def check() -> None:
            reason = self.denial(tool)
            if reason:
                raise DelegationDenied(tool, reason)

        if inspect.iscoroutinefunction(func):

            @functools.wraps(func)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                check()
                return await func(*args, **kwargs)

            return cast(F, async_wrapper)

        @functools.wraps(func)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            check()
            return func(*args, **kwargs)

        return cast(F, sync_wrapper)
