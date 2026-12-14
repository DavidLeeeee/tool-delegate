"""A researcher agent and its summarizer sub-agent: the sub-agent cannot widen what it was given."""

from tool_delegate import Delegation, DelegationDenied

delegation = Delegation(max_depth=3, agents={"researcher": ["search", "fetch", "get_*"], "summarizer": ["search"]})


@delegation.guard
def delete_user(user_id: str) -> str:
    return f"deleted {user_id}"


print("no delegation (the user acts directly):", delegation.allowed("delete_user"))
with delegation.delegate("researcher", tools=["search", "fetch", "get_*"], reason="weekly report"):
    print("researcher may get_user:", delegation.allowed("get_user"))
    with delegation.delegate("summarizer", tools=["search", "delete_user"]):
        print("chain:", " > ".join(delegation.agents()))
        print("summarizer may search:", delegation.allowed("search"))
        try:
            delete_user("7")
        except DelegationDenied as exc:
            print("summarizer delete_user:", exc.reason)
