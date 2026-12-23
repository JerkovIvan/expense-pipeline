"""Expense pipeline: claims.csv + PDFs -> results.csv."""
import argparse
import csv
import hashlib
import os
import re
from pathlib import Path

import policy
from fx import to_eur
from llm import Gemini, QuotaExhausted

FIELDS = ["id", "category", "amount_eur", "decision", "reasoning"]


def load_env(path=".env"):
    if Path(path).exists():
        for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                name, value = line.split("=", 1)
                os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


def norm(text):
    return re.sub(r"\W+", "", str(text).lower())


def find_duplicates(claims, hashes, facts):
    """Map claim id -> ids of other claims that submit the same document."""
    groups = {}
    for claim in claims:
        cid = claim["id"]
        keys = []
        if cid in hashes:
            keys.append(("file", hashes[cid]))
        f = facts.get(cid)
        if f:
            vendor, number = norm(f["vendor"]), norm(f["document_number"])
            if vendor and number:
                keys.append(("number", vendor, number, f["is_credit_note"]))
            elif vendor and f["document_date"]:
                keys.append(("content", vendor, f["document_date"], round(f["total"], 2),
                             norm(f["currency"])))
        for key in keys:
            groups.setdefault(key, []).append(cid)
    duplicates = {}
    for ids in groups.values():
        for cid in ids:
            others = [i for i in ids if i != cid]
            if others:
                duplicates.setdefault(cid, set()).update(others)
    return {cid: sorted(ids, key=int) for cid, ids in duplicates.items()}


def run(claims, documents, extract, convert=to_eur):
    facts, hashes, errors = {}, {}, {}
    quota_error = None
    for n, claim in enumerate(claims, 1):
        cid, name = claim["id"], claim["document"]
        print(f"[{n}/{len(claims)}] claim {cid}: {name}")
        try:
            pdf = (documents / name).read_bytes()
            hashes[cid] = hashlib.sha256(pdf).hexdigest()
            if quota_error:
                raise RuntimeError(quota_error)
            facts[cid] = extract(pdf, claim["description"])
        except QuotaExhausted as e:
            quota_error = errors[cid] = str(e)
        except Exception as e:  # one bad document must not stop the run
            errors[cid] = f"{type(e).__name__}: {e}"
            print(f"  failed: {errors[cid][:150]}")

    duplicates = find_duplicates(claims, hashes, facts)
    rows = []
    for claim in claims:
        cid = claim["id"]
        claim_eur = float(claim["amount_eur"])
        try:
            if cid in errors:
                raise RuntimeError(errors[cid])
            f = facts[cid]
            total = -abs(f["total"]) if f["is_credit_note"] else f["total"]
            amount = convert(total, f["currency"], f["document_date"])
            category, decision, reason = policy.decide(f, amount, claim_eur, duplicates.get(cid, []))
            if amount is None:
                amount = claim_eur
        except Exception as e:
            category, amount, decision = "other", claim_eur, policy.MANUAL
            reason = ("Automatic processing failed, so the amount is taken from the claim; "
                      f"check the document by hand ({str(e)[:100]}).")
        rows.append({"id": cid, "category": category, "amount_eur": f"{amount:.2f}",
                     "decision": decision, "reasoning": " ".join(reason.split())})
    return rows, len(errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--claims", default="claims.csv")
    parser.add_argument("--documents", default="documents")
    parser.add_argument("--policy", default="policy.md")
    parser.add_argument("--output", default="results.csv")
    parser.add_argument("--rpm", type=int, default=12, help="requests per minute")
    args = parser.parse_args()

    load_env()
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise SystemExit("Set GEMINI_API_KEY in the environment or in a .env file.")
    with open(args.claims, encoding="utf-8-sig", newline="") as f:
        claims = list(csv.DictReader(f))
    documents = Path(args.documents)
    missing = [c["document"] for c in claims if not (documents / c["document"]).is_file()]
    if missing:
        raise SystemExit(f"{len(missing)} documents missing in {documents}/, e.g. {missing[0]}")

    model = os.environ.get("GEMINI_MODEL", "gemini-flash-lite-latest")
    llm = Gemini(key, model, Path(args.policy).read_text(encoding="utf-8"), rpm=args.rpm)
    rows, failed = run(claims, documents, llm.extract)
    with open(args.output, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows to {args.output}; {failed} failed.")
    if failed:
        print("Run again to retry failed documents (successful ones are cached).")


if __name__ == "__main__":
    main()
