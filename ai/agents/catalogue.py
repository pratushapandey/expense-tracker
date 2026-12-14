"""The six helpers behind Money AI Team. How each agent is described on the Money AI Team page. What they may really do is in ai/security/policy.py."""

from ai.security import policy
from ai.tools.registry import TOOLS

AGENTS = {
    "finance": ("Spending guide", "Finds where your money went, and spots what's unusual.", "Which subscriptions cost the most?"),
    "budget": ("Budget planner", "Checks what's left, and suggests a budget that fits you.", "Where can I cut back?"),
    "forecast": ("Forecaster", "Looks ahead at your balance and your month end.", "What will next month look like?"),
    "reporting": ("Report writer", "Turns a week, month or year into a short report.", "Summarise my month"),
    "document": ("Document reader", "Reads statements and receipts, and flags repeats.", "Can you read my bank statement?"),
    "automation": ("Organiser", "Prepares bills, budgets, goals and reminders for you to approve.", "Remind me to renew my insurance in 2 weeks"),
}


def cards():
    """Each agent with its permissions, counted from the real lists so the page can't promise something else."""
    found = []
    for slug, (name, does, example) in AGENTS.items():
        tools = policy.ALLOWED[slug]
        found.append({"slug": slug, "name": name, "does": does, "example": example, "changes": sum(TOOLS[tool].risk == policy.MEDIUM for tool in tools),
                      "reads": sum(TOOLS[tool].risk == policy.LOW for tool in tools)})
    return found
