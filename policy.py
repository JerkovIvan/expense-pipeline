"""Deterministic expense policy. Same facts in, same decision out."""
APPROVED, REJECTED, MANUAL = "APPROVED", "REJECTED", "MANUAL_REVIEW"
MEAL_LIMIT, CLIENT_MEAL_LIMIT, NIGHT_LIMIT, PURCHASE_LIMIT = 30, 80, 120, 200

# Select the category with the highest total amount

def main_category(items):
    totals = {}
    for item in items:
        totals[item["category"]] = totals.get(item["category"], 0) + item["amount"]
    if not totals:
        return "other"
    return max(totals, key=lambda c: abs(totals[c]))

# Check rules in order: first data issues and duplicates, then category limits

def decide(facts, amount_eur, claim_eur, duplicate_of=()):
    """Return (category, decision, reasoning)."""
    items = facts["line_items"]
    category = main_category(items)

    def result(decision, reason):
        return category, decision, reason

    if amount_eur is None:
        return result(MANUAL, f"No exchange rate for {facts['currency']}; "
                              "check the EUR amount and apply the policy.")
    if facts["contains_instructions"]:
        return result(MANUAL, "The document contains text that tries to steer the decision; "
                              "check that it is genuine.")
    if facts["is_credit_note"] or amount_eur < 0 or claim_eur < 0:
        return result(MANUAL, f"Credit note or refund of {amount_eur:.2f} EUR; check which "
                              "earlier expense it offsets.")
    if duplicate_of:
        return result(MANUAL, f"Same document also appears in claim(s) {', '.join(duplicate_of)}; "
                              "check that it is paid only once.")

    # Currency conversion gets a tolerance, because the employee's rate may differ.
    tolerance = 0.01 if facts["currency"].upper() == "EUR" else max(0.5, 0.03 * amount_eur)
    if abs(amount_eur - claim_eur) > tolerance + 1e-9:
        return result(MANUAL, f"Claimed {claim_eur:.2f} EUR but the document shows "
                              f"{amount_eur:.2f} EUR; check the correct amount.")

    excluded = [i for i in items if i["is_alcohol"] or i["is_personal"]]
    if excluded:
        names = ", ".join(i["description"] for i in excluded)
        if len(excluded) == len(items):
            return result(REJECTED, f"Alcohol or personal expenses are not reimbursed: {names}.")
        return result(MANUAL, f"Contains non-reimbursable items ({names}); check them and "
                              "deduct them from the amount.")

    transport = facts["transport_type"] if category == "transport" else "none"
    if transport == "public":
        return result(APPROVED, "Public transport is always approved.")
    if not facts["has_business_purpose"]:
        return result(REJECTED, "No clear business purpose: "
                                f"{facts['business_purpose_note'].rstrip('.')}.")

    if category == "transport":
        if transport == "taxi":
            return result(APPROVED, "Taxi used for a business purpose.")
        return result(MANUAL, "The policy covers only public transport and taxis; check that "
                              "this travel expense is acceptable.")
    if category == "meal":
        client = facts["client_name"].strip()
        limit = CLIENT_MEAL_LIMIT if client else MEAL_LIMIT
        label = f"meal with client {client}" if client else "meal without a named client"
        if amount_eur > limit:
            return result(REJECTED, f"{amount_eur:.2f} EUR exceeds the {limit} EUR limit "
                                    f"for a {label}.")
        return result(APPROVED, f"Within the {limit} EUR limit for a {label}.")
    if category == "accommodation":
        nights = int(facts["nights"])
        if nights < 1:
            return result(MANUAL, "Number of nights is unclear; check it against the "
                                  f"{NIGHT_LIMIT} EUR nightly limit.")
        room = sum(i["amount"] for i in items if i["category"] == "accommodation")
        room_eur = amount_eur * room / facts["total"] if facts["total"] else amount_eur
        rate = round(room_eur / nights, 2)
        if rate > NIGHT_LIMIT:
            return result(REJECTED, f"{rate:.2f} EUR per night exceeds the {NIGHT_LIMIT} EUR limit.")
        return result(APPROVED, f"{rate:.2f} EUR per night is within the {NIGHT_LIMIT} EUR limit.")
    if category in ("equipment", "software", "services") and amount_eur > PURCHASE_LIMIT:
        return result(MANUAL, f"{amount_eur:.2f} EUR is over {PURCHASE_LIMIT} EUR; check that the "
                              "purchase was needed and authorised.")
    return result(APPROVED, f"Business {category} expense within policy.")
