"""What every agent shares. An agent gets a Job, uses its own tools and returns findings.

Each finding says where it came from, so a guess is never shown as a fact:
record (the person's own records), estimate, prediction, suggestion or note.
"""

from dataclasses import dataclass, field

from ai.tools import registry


@dataclass
class Job:
    agent: str
    question: str
    task: int | None = None
    approvals: list = field(default_factory=list)
    history: list = field(default_factory=list)  # recent turns of the conversation

    def use(self, name, /, **args):
        """Use a tool as this agent. A change comes back as a request for approval."""
        result = registry.use(self.agent, name, args, self.task)
        if registry.TOOLS[name].describe:
            self.approvals.append(result["id"])
        return result


def finding(kind, text, table=None, bars=None, **more):
    """table is {"head": [...], "rows": [[...]]}. bars is [{"label", "amount"}] with amounts in paise. more can hold choices (quick answers) or goal (a goal to take to Money AI Team)."""
    assert kind in ("record", "estimate", "prediction", "suggestion", "note")
    return {"kind": kind, "text": text, "table": table, "bars": bars, **more}
