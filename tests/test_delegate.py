from __future__ import annotations

import asyncio
import functools
import threading
from dataclasses import dataclass, field
from typing import Any

import pytest

from tool_delegate import Delegation, DelegationDenied, DelegationError, Step


@dataclass
class Principal:
    id: str = "alice"
    attrs: Any = field(default_factory=dict)


@dataclass
class Ctx:
    tool: str
    principal: Any = field(default_factory=Principal)
    phase: str = "call"


def test_no_chain_abstains() -> None:
    d = Delegation()
    assert d.chain() == () and d.agents() == ()
    assert d.check(Ctx("delete_user")) is None
    assert d.check(Ctx("x", principal=None)) is None
    assert d.allowed("anything")


def test_intersection_of_steps() -> None:
    d = Delegation()
    with d.delegate("researcher", tools=["search", "get_*", "send_email"], reason="weekly report") as chain:
        assert chain[0] == Step("researcher", ("search", "get_*", "send_email"), "weekly report")
        assert d.check(Ctx("get_user")) is None
        assert d.check(Ctx("delete_user")) == {"verdict": "deny", "reason": "delegation_scope:researcher"}
        with d.delegate("summarizer", tools=["search", "delete_user"]):
            assert d.agents() == ("researcher", "summarizer")
            assert d.allowed("search")
            assert d.denial("get_user") == "delegation_scope:summarizer"
            assert d.denial("delete_user") == "delegation_scope:researcher"  # a sub-agent cannot widen
            assert d.check(Ctx("delete_user", phase="list"))["verdict"] == "deny"  # type: ignore[index]
        assert d.agents() == ("researcher",)
    assert d.chain() == ()


def test_depth_limit() -> None:
    d = Delegation(max_depth=2)
    with d.delegate("a", tools=["*"]), d.delegate("b", tools=["*"]):
        with pytest.raises(DelegationError, match="deeper than 2: a > b > c"), d.delegate("c", tools=["*"]):
            pass
        assert d.allowed("x")
    too_deep = [Step("a", ("*",)), Step("b", ("*",)), Step("c", ("*",))]
    assert d.denial("x", too_deep) == "delegation_too_deep"


def test_ceilings_and_unknown_agents() -> None:
    d = Delegation.from_config({"agents": {"researcher": ["search", "get_*"]}, "max_depth": 4})
    with d.delegate("researcher", tools=["*"]):
        assert d.allowed("get_user")
        assert d.denial("delete_user") == "delegation_ceiling:researcher"
    with d.delegate("stranger", tools=["*"]):
        assert d.denial("search") == "delegation_unknown_agent:stranger"
    lenient = Delegation(agents={"researcher": ["search"]}, unknown_agents="allow")
    with lenient.delegate("stranger", tools=["*"]):
        assert lenient.allowed("search")


def test_chain_from_principal_attrs() -> None:
    d = Delegation()
    attrs = {"delegation": [{"agent": "bot", "tools": ["search"]}, {"agent": "sub", "tools": ["search", "x"]}]}
    assert d.check(Ctx("search", Principal(attrs=attrs))) is None
    assert d.check(Ctx("x", Principal(attrs=attrs))) == {"verdict": "deny", "reason": "delegation_scope:bot"}
    assert d.check(Ctx("x", Principal(attrs={"delegation": []}))) is None
    for bad in ("bot", [3], [{"agent": "bad agent", "tools": ["x"]}], [{"agent": "a", "tools": "x"}]):
        assert d.check(Ctx("x", Principal(attrs={"delegation": bad}))) == {
            "verdict": "deny",
            "reason": "delegation_invalid",
        }
    with d.delegate("inner", tools=["y", "search"]):  # code can only narrow what the caller was given
        assert d.check(Ctx("y", Principal(attrs=attrs))) == {"verdict": "deny", "reason": "delegation_scope:bot"}
        assert d.check(Ctx("search", Principal(attrs=attrs))) is None
        assert d.check(Ctx("y", Principal())) is None


def test_step_validation() -> None:
    d = Delegation()
    bad: list[tuple[Any, Any, Any, str]] = [
        ("", ["x"], None, "agent id"),
        ("has space", ["x"], None, "agent id"),
        ("a", "x", None, "list"),
        ("a", [""], None, "non-empty"),
        ("a", ["x"], 3, "reason"),
    ]
    for agent, tools, reason, message in bad:
        with pytest.raises(DelegationError, match=message), d.delegate(agent, tools, reason=reason):
            pass
    for kwargs in ({"max_depth": 0}, {"max_depth": True}, {"unknown_agents": "warn"}):
        with pytest.raises(DelegationError):
            Delegation(**kwargs)
    with pytest.raises(DelegationError, match="unknown key"):
        Delegation.from_config({"depth": 2})
    with pytest.raises(DelegationError, match="table"):
        Delegation.from_config({"agents": ["x"]})
    assert Delegation.config_section == "delegate" and Delegation.name == "delegate"


def test_context_follows_threads_and_tasks() -> None:
    d = Delegation()
    seen: list[tuple[str, ...]] = []

    async def worker() -> None:
        seen.append(d.agents())

    async def main() -> None:
        with d.delegate("bot", tools=["search"]):
            await asyncio.create_task(worker())
        await asyncio.create_task(worker())

    asyncio.run(main())
    thread = threading.Thread(target=lambda: seen.append(d.agents()))
    with d.delegate("bot", tools=["search"]):
        thread.start()
        thread.join()
    assert seen == [("bot",), (), ()]  # plain threads start empty: no accidental inheritance


def test_filter_and_guard() -> None:
    d = Delegation()

    class Tool:
        name = "get_user"

    tools = ["search", {"name": "get_user"}, Tool(), {"name": "delete_user"}, object()]
    assert d.filter(tools) == tools
    with d.delegate("bot", tools=["search", "get_*"]):
        assert d.filter(tools) == tools[:3]
        assert d.filter([{"n": "search"}], name=lambda t: t["n"]) == [{"n": "search"}]

    @d.guard
    def delete_user(user_id: str) -> str:
        return user_id

    @d.guard(name="search")
    async def find(q: str) -> str:
        return q

    assert delete_user("7") == "7"
    with d.delegate("bot", tools=["search"]):
        with pytest.raises(DelegationDenied, match="delete_user: delegation_scope:bot") as info:
            delete_user("7")
        assert info.value.reason == "delegation_scope:bot"
        assert asyncio.run(find("q")) == "q"
    with d.delegate("bot", tools=["x"]), pytest.raises(DelegationDenied):
        asyncio.run(find("q"))
    with pytest.raises(ValueError, match="name="):
        d.guard(functools.partial(print))


def test_chains_of_two_delegations_are_independent() -> None:
    a, b = Delegation(), Delegation()
    with a.delegate("x", ["t"]):
        assert b.chain() == ()
        with b.delegate("y", ["u"]):
            assert a.agents() == ("x",) and b.agents() == ("y",)
        assert b.chain() == ()
    assert a.chain() == ()
