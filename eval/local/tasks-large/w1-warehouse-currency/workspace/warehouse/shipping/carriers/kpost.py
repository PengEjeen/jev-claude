"""Carrier kpost: weight brackets are (max grams or None, fee in USD cents)."""

TABLE = ((500, 380), (2000, 690), (10000, 1290), (None, 2590))
FUEL_BPS = 700

# Native KRW table (whole won) used when the customer is billed in KRW.
NATIVE_TABLES = {"KRW": ((500, 4800), (2000, 8900), (10000, 16500), (None, 33000))}
