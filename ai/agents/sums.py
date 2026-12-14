"""Money sums worked out in code, so a model never has to. answer(question) returns findings, or None if it isn't a sum."""

import ast
import operator
import re

from ai.agents import words
from ai.agents.base import finding
from app import rupees

YEARS = re.compile(r"\b(\d{1,2}(?:\.\d)?) ?(?:years?|yrs?)\b", re.I)
MONTHS = re.compile(r"\b(\d{1,3}) ?months?\b", re.I)
RATE = re.compile(r"\b(\d{1,2}(?:\.\d{1,2})?)\s*(?:%|per ?cent)", re.I)
SIGNS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def months_in(text):
    return round(float(found[1]) * 12) if (found := YEARS.search(text)) else int(found[1]) if (found := MONTHS.search(text)) else None


def plain_number(value):
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def worked_out(text):
    """Only numbers with + - * / and brackets. It's read as a sum, and nothing in it is ever run."""
    def value(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -value(node.operand)
        if isinstance(node, ast.BinOp) and type(node.op) in SIGNS:
            return SIGNS[type(node.op)](value(node.left), value(node.right))
        raise ValueError
    try:
        result = value(ast.parse(text, mode="eval").body)
        return result if abs(result) < 1e15 else None
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, RecursionError, MemoryError):
        return None


def answer(question):
    text = words.plain(question).strip()
    rate, months = RATE.search(text), months_in(text)
    amount = words.amount(RATE.sub(" ", text))
    if re.search(r"\btax\b", text, re.I) and (salary := words.amount(text)) and salary >= 10000000 and not rate and not re.search(r"\b(?:gst|property|road|paid|log|add)\b", text, re.I):
        return income_tax(salary)
    if re.search(r"\bemi\b", text, re.I) and amount and rate and months:
        return emi(amount, float(rate[1]), months)
    if re.search(r"\bsip\b|\b(?:invest|save|put|deposit)\w*\b.*(?:\ba|per|every|each) month", text, re.I) and amount and rate and months:
        return monthly_growth(amount, float(rate[1]), months)
    if re.search(r"\b(?:fd|fixed deposit|compound|lump ?sum|invest\w*)\b", text, re.I) and amount and rate and months:
        grown = round(amount * (1 + float(rate[1]) / 100) ** (months / 12))
        return [finding("estimate", f"{rupees(amount)} growing at {rate[1]}% a year for {length(months)} becomes about {rupees(whole(grown))}. That's {rupees(whole(grown - amount))} more than you put in, before tax.")]
    if found := re.search(r"(\d+(?:\.\d+)?)\s*(?:%|per ?cent) (?:of|on) (.+)", text, re.I):
        if base := words.amount(found[2]):
            return [finding("estimate", f"{found[1]}% of {rupees(base)} is {rupees(round(base * float(found[1]) / 100))}.")]
    sum_ = re.sub(r"^\W*(?:what(?:'s| is)|how much is|calculate|work out|solve)\s+|[=?\s]+$", "", text, flags=re.I).replace("×", "*").replace("÷", "/").replace("x", "*").replace(",", "").replace("₹", "")
    if re.fullmatch(r"[\d\s.+\-*/()]{3,80}", sum_) and re.search(r"\d\s*[+\-*/]\s*[\d(]", sum_) and "**" not in sum_ and "//" not in sum_ and not re.fullmatch(r"\d+([-/])\d+\1\d+", sum_.strip()):
        if (result := worked_out(sum_.strip())) is not None:
            return [finding("estimate", f"{' '.join(sum_.split())} = {plain_number(result)}")]
    return None


LAKH = 100000_00
SLABS = [(4, 0), (8, 5), (12, 10), (16, 15), (20, 20), (24, 25), (None, 30)]  # lakhs, percent. New regime, from 2025-26.


def income_tax(salary):
    """A salaried person's tax under the new regime, with the standard deduction, rebate and cess."""
    taxable, tax, start = max(0, salary - 75000_00), 0, 0
    if taxable > 50 * LAKH:
        return [finding("note", "Above ₹50 lakh a surcharge applies, so I can't work that out reliably. The Income Tax website has a free calculator.")]
    for end, percent in SLABS:
        upto = min(taxable, end * LAKH) if end else taxable
        tax += max(0, upto - start) * percent // 100
        start = end * LAKH if end else start
    if taxable <= 12 * LAKH:
        tax = 0
    else:
        tax = min(tax, taxable - 12 * LAKH)  # just above the limit, the tax is never more than the extra income
    tax = tax * 104 // 100
    said = f"On a salary of {rupees(salary)} a year, income tax in the new regime is about {rupees(whole(tax))}, or {rupees(whole(tax // 12))} a month." if tax else f"On a salary of {rupees(salary)} a year, you'd pay no income tax in the new regime."
    return [finding("estimate", said + f" That's after the ₹75,000 standard deduction, which leaves {rupees(taxable)} taxable."),
            finding("note", "This uses the slabs announced for 2025-26. Check the current ones on the Income Tax website. The old regime may cost less if you have large deductions.")]


def whole(paise):
    return paise // 100 * 100


def length(months):
    years, left = divmod(months, 12)
    return " and ".join(f"{n} {unit}{'' if n == 1 else 's'}" for n, unit in ((years, "year"), (left, "month")) if n)


def emi(amount, rate, months):
    step = rate / 1200
    each = amount / months if not step else amount * step * (1 + step) ** months / ((1 + step) ** months - 1)
    total = each * months
    return [finding("estimate", f"The EMI for {rupees(amount)} at {rate:g}% a year for {length(months)} is about {rupees(whole(round(each)))} a month. You'd pay about {rupees(whole(round(total - amount)))} in interest, {rupees(whole(round(total)))} in all. Fees aren't included.")]


def monthly_growth(amount, rate, months):
    step = rate / 1200
    grown = amount * months if not step else amount * ((1 + step) ** months - 1) / step * (1 + step)
    put = amount * months
    return [finding("estimate", f"{rupees(amount)} a month for {length(months)} at {rate:g}% a year could grow to about {rupees(whole(round(grown)))}. You'd put in {rupees(put)}, and {rupees(whole(round(grown - put)))} would be growth. Returns aren't guaranteed, and the value can fall.")]
