# AI expense processing pipeline

## Run
Requires Python 3.9+.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # Windows: copy .env.example .env
# put your key from aistudio.google.com/api-keys into .env
# put the 40 PDFs into documents/
python pipeline.py
python -m unittest discover -s tests -t .
```
The key can also be set as the `GEMINI_API_KEY` environment variable. `.env` is git-ignored.

## Model
Google Gemini `gemini-flash-lite-latest` (override with `GEMINI_MODEL`). It is free, its limits
(about 15 requests/minute, 500/day) cover 40 documents, it reads PDFs directly (no separate
OCR step) and it can return JSON that follows a schema.

## How results are produced
1. **Extraction (AI).** One request per claim: the PDF, the claim description and the policy.
   The model returns facts only: vendor, number, date, currency, total, line items with
   category and alcohol/personal flags, nights, transport type, client name, business purpose.
2. **EUR conversion.** Daily rate for the document date from the free fawazahmed0 exchange API.
3. **Duplicates.** Same file contents, same vendor + document number, or (without a number)
   same vendor, date, total and currency.
4. **Decision (code).** `policy.py` applies the rules, so limits are exact, testable and
   explainable. The model never chooses the decision. The limits are constants in `policy.py`;
   `policy.md` is loaded into the prompt as context, so a policy change must update both.

The category is the one with the largest total among the line items.

**Reliability:** requests are spaced to 12 per minute; 429, 5xx, timeouts and malformed replies
are retried with exponential backoff (honouring `retryDelay`); answers are cached in `.cache/`,
so a rerun only repeats failed documents; a failed document becomes `MANUAL_REVIEW`.

## Interpretations where the policy is silent
- Amount mismatch: manual review. For foreign currencies a difference of 3% (at least 0.50 EUR)
  is allowed because exchange rates differ.
- Only alcohol/personal items: rejected. Mixed with business items: manual review.
- No clear business purpose: rejected (public transport is always approved, per rule 2).
- Over a meal or nightly limit: the whole claim is rejected, with no partial payment.
- Flights, fuel, car rental: manual review. `other` with a business purpose: approved.
- All claims sharing a document are flagged, including the first one.

## With more time
- A labelled set of expected results, and measured accuracy per field.
- A second extraction pass when line items do not add up to the total.
- Fuzzy duplicate detection for rescanned or photographed receipts.
- Policy limits in a config file; partial approval amounts; a small review UI.

## Protecting against regressions
Keep a hand-checked `expected.csv` for the 40 documents. After any prompt or model change, run
the pipeline and compare category, amount and decision; fail on any change in decision or
amount, and have a person review the differences. Repeat the run a few times with the cache
cleared to spot unstable answers, pin an exact model version instead of `-latest`, and run the
unit tests (no API needed) on every commit. Add every production mistake to the labelled set.
