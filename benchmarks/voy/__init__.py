"""VOY regression family: adversarial tests built from failures a competitor's product is REPORTED to have had.

Sources are one third-party review site and one competitor marketing post. Both are UNVERIFIED by us: nothing here
states them as established fact, each VOY id names a reported failure shape, and the tests check our own engine against
an explicit criterion. The generators in this package are independent of the repo's own fixtures (`runtime/tests/fixtures`,
`r7_f2_play.py`, the account-ledger tests): own seeds, briefs, phrasings and an adversarial narrator. The oracles read the
event log with raw SQL and recompute money and items from the events; they import nothing from the code under test.
"""
