"""Conversion to EUR using daily rates of the free fawazahmed0 exchange API."""
from functools import lru_cache

import requests

URLS = ("https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@{d}/v1/currencies/eur.json",
        "https://{d}.currency-api.pages.dev/v1/currencies/eur.json")


@lru_cache(maxsize=None)
def _rates(day):
    for url in URLS:
        try:
            r = requests.get(url.format(d=day), timeout=20)
            r.raise_for_status()
            return r.json()["eur"]
        except (requests.RequestException, KeyError, ValueError):
            continue
    return None

# Use the rate from the document date, or the latest one as a fallback

def to_eur(amount, currency, day):
    """Return the amount in EUR, or None if no rate is available."""
    code = currency.strip().lower()
    if code == "eur":
        return round(amount, 2)
    rates = (_rates(day) if day else None) or _rates("latest")
    if not rates or not rates.get(code):
        return None
    return round(amount / rates[code], 2)
