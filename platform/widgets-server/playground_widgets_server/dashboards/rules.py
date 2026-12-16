"""Who may open a tenant dashboard: its assignment rules ({tenants, provider, grants}; every condition must hold)."""

from __future__ import annotations

def check_rule(rule) -> str | None:
    """None if an assignment rule is well formed, else what is wrong."""
    if not isinstance(rule, dict) or not rule or set(rule) - {"tenants", "provider", "grants"}:
        return "a rule has one or more of: tenants, provider, grants"
    if "tenants" in rule and (not isinstance(rule["tenants"], list) or not rule["tenants"]):
        return "tenants is a list of tenant ids"
    if "provider" in rule and not str(rule["provider"] or "").strip():
        return "provider names a tenant provider"
    for g in rule.get("grants") or []:
        if not isinstance(g, dict) or not g.get("dimension") or not g.get("value"):
            return "each grant condition has a dimension and a value"
    if "grants" in rule and not rule["grants"]:
        return "grants is a list of {dimension, value}"
    return None


def matches(rule: dict, scope) -> bool:
    """Whether a tenant (its current Scope) matches an assignment rule: every condition holds."""
    if check_rule(rule):
        return False
    if "tenants" in rule and scope.tenant not in rule["tenants"]:
        return False
    if "provider" in rule and scope.provider != rule["provider"]:
        return False
    for g in rule.get("grants") or []:
        vals = scope.values(g["dimension"])
        if not (g["value"] in vals or (not g.get("exactly") and "*" in vals)):
            return False
    return True


def describe(rule: dict) -> str:
    parts = []
    if rule.get("tenants"):
        parts.append("tenant " + " or ".join(rule["tenants"]))
    if rule.get("provider"):
        parts.append(f"provider {rule['provider']}")
    for g in rule.get("grants") or []:
        parts.append(f"{g['dimension']} has {g['value']}" + (" (exactly)" if g.get("exactly") else ""))
    return " and ".join(parts)


def tenant_may_open(dash: dict, scope) -> bool:
    return dash["audience"] == "tenant" and any(matches(r["rule"], scope) for r in dash["assignments"])
