"""Which agent may use which tool, and how risky each tool is. Anything not listed is refused."""

LOW, MEDIUM, HIGH, PROHIBITED = "low", "medium", "high", "prohibited"

# Never offered as tools. Listed so a request for one is recorded as a security event, not just an unknown name.
NEVER = {"make_payment", "transfer_money", "send_money", "recharge_phone", "read_otp", "read_upi_pin", "read_password", "change_password",
         "reset_credentials", "read_environment", "read_secret", "run_sql", "run_python", "connect_bank", "approve_request", "freeze_account"}
TOO_RISKY = {"delete_expense", "delete_expenses", "delete_income", "delete_bill", "delete_goal", "delete_account", "bulk_update", "import_transactions",
             "change_email", "change_phone"}

READ = {"get_user_expenses", "get_user_income", "get_monthly_summary", "get_spending_categories", "get_transaction_history"}
ALLOWED = {
    "finance": READ | {"get_unusual_spending", "get_health_score", "get_accounts", "get_net_worth", "get_recurring_payments", "get_monthly_story",
                       "get_named_payments", "get_groups"},
    "budget": {"get_budget_status", "get_monthly_summary", "get_category_averages", "get_savings_goals", "get_upcoming_bills", "get_month_end_prediction"},
    "forecast": {"get_forecast", "get_month_end_prediction", "get_category_averages", "get_upcoming_bills"},
    "document": {"get_spending_categories", "add_expense"},
    "automation": {"get_upcoming_bills", "get_savings_goals", "get_budget_status", "get_monthly_summary", "get_category_averages", "get_spending_categories",
                   "create_bill_reminder", "turn_on_bill_reminders", "update_budget", "set_category_limit", "create_savings_goal", "move_goal_date", "add_expense", "create_user_notification",
                   "get_user_expenses", "generate_financial_report", "get_recurring_payments", "get_unusual_spending", "get_forecast", "get_month_end_prediction", "add_tax_tag",
                   "get_autopilot_jobs", "switch_on_autopilot"},
    "research": {"look_up", "get_weather", "get_exchange_rate"},  # public sources only. It can't read anyone's records
    "team": set(),  # plans through the other agents, and has no tools of its own
    "reporting": READ | {"generate_financial_report", "get_savings_goals"},
    "security": set(),
}


def risk_of(name, tools):
    if name in NEVER:
        return PROHIBITED
    if name in TOO_RISKY:
        return HIGH
    return tools[name].risk if name in tools else PROHIBITED


def may_use(agent, name):
    return name in ALLOWED.get(agent, ())
