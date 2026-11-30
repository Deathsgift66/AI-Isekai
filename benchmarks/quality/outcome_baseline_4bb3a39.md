# Outcome gates (commit 4bb3a39, the runtime before batch AG3)

**offline outcome proxy (scripted players, scripted template narrator): measured from the event log, not a quality score.**

Seeds o1, o2, o3, o4, o5, o6; 70 turns per session. Rates: point estimate, Wilson 95% interval, k/n. A gate passes when the point estimate and the lower bound both clear the threshold.

## exploration: FAIL

| Gate | Measured | Threshold | Pass |
|---|---|---|---|
| adjudicated acts | 107 | >= 60 | yes |
| typed persistent effect | 0.112 [0.07, 0.19] (12/107) | >= 0.8 (lower bound >= 0.7) | NO |
| failures that leave a mark | 0.170 [0.09, 0.30] (8/47) | >= 0.6 (lower bound >= 0.45) | NO |
| later used or referenced | 0.500 [0.25, 0.75] (6/12) | >= 0.5 (lower bound >= 0.4) | NO |
| later used (event log) | 0.500 [0.25, 0.75] (6/12) | >= 0.25 | yes |
| distinct effect types | 6 | >= 3 | yes |
| effects that silently vanish | 0.000 [0.00, 0.24] (0/12) | <= 0.0 | yes |
| median turns to first use | 5.5 | <= 20 | yes |

Attempted 150; not adjudicated as this category: 9 misread by interpretation (taken as talk), 19 open attempts the offline placeholder answered (need the referee model).
Bands {'success': 18, 'partial': 42, 'failure': 47}; used by {'cause': 0, 'id': 6, 'goods': 0, 'bond': 0}; referenced 0.000 [0.00, 0.24] (0/12); observable in the act's own turn 0.917 [0.65, 0.99] (11/12).
Effect types: claim:custom, condition, damage, discover, learn:witnessed, relate:trust-.
By family (adjudicated acts with an effect): climb 0.429 [0.21, 0.67] (6/14); flee 0.000 [0.00, 0.15] (0/22); open n/a (0); search 0.070 [0.03, 0.17] (4/57); sneak 0.143 [0.04, 0.40] (2/14).

## crafting: FAIL

| Gate | Measured | Threshold | Pass |
|---|---|---|---|
| adjudicated acts | 224 | >= 60 | yes |
| typed persistent effect | 0.000 [0.00, 0.02] (0/224) | >= 0.8 (lower bound >= 0.7) | NO |
| failures that leave a mark | 0.000 [0.00, 0.06] (0/56) | >= 0.6 (lower bound >= 0.45) | NO |
| later used or referenced | n/a (0) | >= 0.5 (lower bound >= 0.4) | NO |
| later used (event log) | n/a (0) | >= 0.25 | NO |
| distinct effect types | 0 | >= 3 | NO |
| effects that silently vanish | n/a (0) | <= 0.0 | yes |
| median turns to first use | n/a | <= 20 | NO |

Attempted 224; not adjudicated as this category: 0 misread by interpretation (taken as talk), 0 open attempts the offline placeholder answered (need the referee model).
Bands {'success': 71, 'partial': 97, 'failure': 56}; used by {'cause': 0, 'id': 0, 'goods': 0, 'bond': 0}; referenced n/a (0); observable in the act's own turn n/a (0).
Effect types: none.
By family (adjudicated acts with an effect): craft 0.000 [0.00, 0.02] (0/224).

## persuasion: FAIL

| Gate | Measured | Threshold | Pass |
|---|---|---|---|
| adjudicated acts | 251 | >= 60 | yes |
| typed persistent effect | 0.347 [0.29, 0.41] (87/251) | >= 0.8 (lower bound >= 0.7) | NO |
| failures that leave a mark | 1.000 [0.94, 1.00] (64/64) | >= 0.6 (lower bound >= 0.45) | yes |
| later used or referenced | 0.563 [0.46, 0.66] (49/87) | >= 0.5 (lower bound >= 0.4) | yes |
| later used (event log) | 0.092 [0.05, 0.17] (8/87) | >= 0.25 | NO |
| distinct effect types | 2 | >= 3 | NO |
| effects that silently vanish | 0.000 [0.00, 0.04] (0/87) | <= 0.0 | yes |
| median turns to first use | 12.0 | <= 20 | yes |

Attempted 253; not adjudicated as this category: 0 misread by interpretation (taken as talk), 0 open attempts the offline placeholder answered (need the referee model).
Bands {'success': 80, 'partial': 107, 'failure': 64}; used by {'cause': 0, 'id': 0, 'goods': 0, 'bond': 8}; referenced 0.552 [0.45, 0.65] (48/87); observable in the act's own turn 1.000 [0.96, 1.00] (87/87).
Effect types: relate:respect-, relate:trust+.
By family (adjudicated acts with an effect): persuade 0.347 [0.29, 0.41] (87/251).

## trade: FAIL

| Gate | Measured | Threshold | Pass |
|---|---|---|---|
| adjudicated acts | 48 | >= 60 | NO |
| typed persistent effect | 0.979 [0.89, 1.00] (47/48) | >= 0.8 (lower bound >= 0.7) | yes |
| failures that leave a mark | 0.000 [0.00, 0.79] (0/1) | not gated | - |
| later used or referenced | 0.851 [0.72, 0.93] (40/47) | >= 0.5 (lower bound >= 0.4) | yes |
| later used (event log) | 0.468 [0.33, 0.61] (22/47) | >= 0.25 | yes |
| distinct effect types | 2 | >= 3 | NO |
| effects that silently vanish | 0.000 [0.00, 0.08] (0/47) | <= 0.0 | yes |
| median turns to first use | 5.5 | <= 20 | yes |

Attempted 48; not adjudicated as this category: 0 misread by interpretation (taken as talk), 0 open attempts the offline placeholder answered (need the referee model).
Bands {'success': 47, 'partial': 0, 'failure': 1}; used by {'cause': 0, 'id': 0, 'goods': 22, 'bond': 0}; referenced 0.489 [0.35, 0.63] (23/47); observable in the act's own turn 1.000 [0.92, 1.00] (47/47).
Effect types: transfer:in:goods, transfer:out:goods.
By family (adjudicated acts with an effect): buy 0.979 [0.89, 1.00] (47/48).

## relationships: FAIL

| Gate | Measured | Threshold | Pass |
|---|---|---|---|
| adjudicated acts | 232 | >= 60 | yes |
| typed persistent effect | 0.466 [0.40, 0.53] (108/232) | >= 0.8 (lower bound >= 0.7) | NO |
| failures that leave a mark | 0.366 [0.24, 0.52] (15/41) | >= 0.6 (lower bound >= 0.45) | NO |
| later used or referenced | 0.454 [0.36, 0.55] (49/108) | >= 0.5 (lower bound >= 0.4) | NO |
| later used (event log) | 0.046 [0.02, 0.10] (5/108) | >= 0.25 | NO |
| distinct effect types | 4 | >= 3 | yes |
| effects that silently vanish | 0.000 [0.00, 0.03] (0/108) | <= 0.0 | yes |
| median turns to first use | 7.0 | <= 20 | yes |

Attempted 275; not adjudicated as this category: 12 misread by interpretation (taken as talk), 0 open attempts the offline placeholder answered (need the referee model).
Bands {'success': 137, 'partial': 54, 'failure': 41}; used by {'cause': 0, 'id': 0, 'goods': 0, 'bond': 5}; referenced 0.435 [0.35, 0.53] (47/108); observable in the act's own turn 0.852 [0.77, 0.91] (92/108).
Effect types: relate:affection+, relate:respect+, relate:respect-, transfer:out:goods.
By family (adjudicated acts with an effect): gift 1.000 [0.94, 1.00] (61/61); perform 0.552 [0.38, 0.72] (16/29); thanks 0.273 [0.13, 0.48] (6/22); work 0.208 [0.15, 0.29] (25/120).

## combat: PENDING (blocks combat stage 1 (Wave 2))

Gates defined (docs/proposals/meaningful_outcomes_v1.md); nothing to measure until the system exists.

## magic: PENDING (blocks magic F1 (after World Genesis frameworks))

Gates defined (docs/proposals/meaningful_outcomes_v1.md); nothing to measure until the system exists.

