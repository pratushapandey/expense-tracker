"""Every tool call goes through use(): permission, risk, arguments, approval and the log, in that order.

No tool takes a user id. Each one works for the signed-in person, whom Cashlume's own sign-in put in g.user.
"""

import time
from dataclasses import dataclass
from typing import Callable

from pydantic import BaseModel, ConfigDict, ValidationError

from ai.security import approvals, audit, policy
from ai.security.guard import clean


class ToolError(Exception):
    """The message is safe to show."""


class Args(BaseModel):
    """Unknown names are refused, so a model can't slip in something like user_id."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


@dataclass(frozen=True)
class Tool:
    name: str
    args: type[Args]
    run: Callable
    risk: str
    describe: Callable | None  # the exact change in words, for the approval card


TOOLS: dict[str, Tool] = {}


def tool(args=Args, risk=policy.LOW, describe=None):
    def add(run):
        assert risk == policy.LOW or describe, f"{run.__name__} changes something, so it needs a description"
        TOOLS[run.__name__] = Tool(run.__name__, args, run, risk, describe)
        return run
    return add


def permitted(agent, name, task):
    """The tool, or a ToolError and a security event. Used before asking and again before doing."""
    risk = policy.risk_of(name, TOOLS)
    if risk in (policy.PROHIBITED, policy.HIGH) or not policy.may_use(agent, name):
        audit.log("Blocked a tool call", f"{name} ({risk})", kind="security", agent=agent, task=task)
        raise ToolError("The assistant isn't allowed to do that.")
    return TOOLS[name]


def checked(found, args):
    try:
        return found.args.model_validate(args)
    except ValidationError as error:
        first = error.errors(include_url=False, include_input=False)[0]
        raise ToolError(f"{'.'.join(map(str, first['loc'])) or found.name}: {first['msg']}".replace("Value error, ", "")) from None


def use(agent, name, args, task=None):
    """Run a read-only tool now, or turn a change into a request for the person to approve."""
    started, outcome = time.time(), "refused"
    try:
        found = permitted(agent, name, task)
        values = checked(found, args)
        if found.risk == policy.MEDIUM:
            result, outcome = approvals.propose(task, agent, name, values.model_dump(mode="json")), "needs approval"
            return result
        result, outcome = clean(found.run(values)), "ok"
        return result
    except ToolError:
        raise
    except Exception:
        outcome = "failed"
        raise
    finally:
        audit.tool_used(task, agent, name, args, outcome, started)


def run_approved(agent, name, args, task):
    """Only approvals.approve() calls this, after the person's button press has been checked."""
    started, outcome = time.time(), "failed"
    try:
        found = permitted(agent, name, task)
        result, outcome = found.run(checked(found, args)), "done"
        return result
    finally:
        audit.tool_used(task, agent, name, args, outcome, started)
