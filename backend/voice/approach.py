FINANCIAL = ("foreclosure", "nts", "notice_of_default", "tax", "lien", "auction")
LOSS = ("probate", "inherited", "estate", "heir")
FAMILY = ("divorce", "separation")
HOUSING = ("eviction",)

NEVER_RAISE = (
    "Never bring up debts, taxes, liens, foreclosure, auctions, court cases, deaths, estates "
    "or family matters unless the seller raises them first."
)

GUIDANCE = {
    "financial": "Owner may be under financial pressure. Be patient, let them lead, no urgency.",
    "loss": "Owner may be dealing with a loss or settling an estate. Lead with kindness and go slow.",
    "family": "Owner may be going through a family change. Keep it light and private.",
    "housing": "Owner may be dealing with tenants. Ask how the property is being used.",
    "vacant": "Property may be empty. Ask about its current use.",
    "landlord": "Owner may be a tired landlord. Ask how renting it has been going.",
}

NO_NUMBERS = (
    "Owner may be in foreclosure. Do not state a value, price, offer or what they would net; "
    "say the team will follow up with numbers."
)


def category(distress_type) -> str | None:
    value = (distress_type or "").lower() if isinstance(distress_type, str) else ""
    if not value:
        return None
    for name, keys in (("financial", FINANCIAL), ("loss", LOSS), ("family", FAMILY), ("housing", HOUSING)):
        if any(key in value for key in keys):
            return name
    if "vacant" in value:
        return "vacant"
    if "landlord" in value or "absentee" in value:
        return "landlord"
    return None


def in_foreclosure(distress_type) -> bool:
    value = (distress_type or "").lower() if isinstance(distress_type, str) else ""
    return any(key in value for key in ("foreclosure", "nts", "notice_of_default"))


def approach_lines(distress_type) -> list[str]:
    name = category(distress_type)
    if not name:
        return []
    lines = [f"Approach: {GUIDANCE[name]}"]
    if name in ("financial", "loss", "family", "housing"):
        lines.append(NEVER_RAISE)
    if in_foreclosure(distress_type):
        lines.append(NO_NUMBERS)
    return lines
