"""Reports: a period in numbers, with a chart and the changes worth knowing."""

from datetime import date

from ai.agents import words
from ai.agents.base import finding
from app import rupees


def run(job):
    start, end, label = words.period(job.question, date.today())
    data = job.use("generate_financial_report", start=start, end=end)
    if not data["in"] and not data["out"]:
        return [finding("note", f"Nothing was logged {label}, so there's nothing to report.")]
    kept = data["in"] - data["out"]
    found = [finding("record", f"Money {label}: {rupees(data['in'])} in and {rupees(data['out'])} out, so {rupees(abs(kept))} {'kept' if kept >= 0 else 'more went out than came in'}.",
                     bars=[{"label": row["category"], "amount": row["amount"]} for row in data["categories"][:8]] or None)]
    if data["categories"]:
        top = data["categories"][0]
        found.append(finding("record", f"{top['category']} was the biggest part: {rupees(top['amount'])}, or {top['amount'] * 100 // data['out']}% of spending."))
    months = [month for month in job.use("get_monthly_summary", months=6) if month["income"] or month["spent"]]
    if len(months) > 1:
        found.append(finding("record", "Month by month:", {"head": ["Month", "In", "Out"], "rows": [[m["month"], rupees(m["income"]), rupees(m["spent"])] for m in months]}))
    return found + [finding("note", "For a PDF or Excel copy, open Reports.")]
