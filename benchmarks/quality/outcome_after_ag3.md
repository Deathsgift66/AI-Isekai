# Outcome gates (4bb3a39 with batch AG3)

**offline outcome proxy (scripted players, scripted template narrator): measured from the event log, not a quality score.**

Seeds o1, o2, o3, o4, o5, o6; 70 turns per session. Rates: point estimate, Wilson 95% interval, k/n. A gate passes when the point estimate and the lower bound both clear the threshold.

## exploration: PASS

| Gate | Measured | Threshold | Pass |
|---|---|---|---|
| adjudicated acts | 133 | >= 60 | yes |
| typed persistent effect | 0.865 [0.80, 0.91] (115/133) | >= 0.8 (lower bound >= 0.7) | yes |
| failures that leave a mark | 0.797 [0.68, 0.88] (47/59) | >= 0.6 (lower bound >= 0.45) | yes |
| later used or referenced | 0.835 [0.76, 0.89] (96/115) | >= 0.5 (lower bound >= 0.4) | yes |
| later used (event log) | 0.704 [0.62, 0.78] (81/115) | >= 0.25 | yes |
| distinct effect types | 12 | >= 3 | yes |
| effects that silently vanish | 0.000 [0.00, 0.03] (0/115) | <= 0.0 | yes |
| median turns to first use | 6.0 | <= 20 | yes |

Attempted 191; not adjudicated as this category: 10 misread by interpretation (taken as talk), 22 open attempts the offline placeholder answered (need the referee model).
Bands {'success': 23, 'partial': 51, 'failure': 59}; used by {'cause': 6, 'id': 75, 'goods': 0, 'bond': 0}; referenced 0.383 [0.30, 0.47] (44/115); observable in the act's own turn 0.957 [0.90, 0.98] (110/115).
Effect types: claim:feature_cache, claim:feature_hide, claim:feature_perch, claim:feature_roofway, claim:feature_route, claim:seen, condition, damage, discover, learn:witnessed, move, relate:trust-.
By family (adjudicated acts with an effect): climb 0.944 [0.74, 0.99] (17/18); flee 0.944 [0.74, 0.99] (17/18); open n/a (0); search 0.800 [0.70, 0.87] (60/75); sneak 0.955 [0.78, 0.99] (21/22).

## crafting: PASS

| Gate | Measured | Threshold | Pass |
|---|---|---|---|
| adjudicated acts | 217 | >= 60 | yes |
| typed persistent effect | 1.000 [0.98, 1.00] (217/217) | >= 0.8 (lower bound >= 0.7) | yes |
| failures that leave a mark | 1.000 [0.94, 1.00] (56/56) | >= 0.6 (lower bound >= 0.45) | yes |
| later used or referenced | 0.889 [0.84, 0.92] (193/217) | >= 0.5 (lower bound >= 0.4) | yes |
| later used (event log) | 0.562 [0.50, 0.63] (122/217) | >= 0.25 | yes |
| distinct effect types | 5 | >= 3 | yes |
| effects that silently vanish | 0.000 [0.00, 0.02] (0/217) | <= 0.0 | yes |
| median turns to first use | 3.0 | <= 20 | yes |

Attempted 217; not adjudicated as this category: 0 misread by interpretation (taken as talk), 0 open attempts the offline placeholder answered (need the referee model).
Bands {'success': 67, 'partial': 94, 'failure': 56}; used by {'cause': 1, 'id': 121, 'goods': 0, 'bond': 0}; referenced 0.871 [0.82, 0.91] (189/217); observable in the act's own turn 1.000 [0.98, 1.00] (217/217).
Effect types: condition, consume, create:item, damage, make:item.
By family (adjudicated acts with an effect): craft 1.000 [0.98, 1.00] (217/217).

## persuasion: PASS

| Gate | Measured | Threshold | Pass |
|---|---|---|---|
| adjudicated acts | 247 | >= 60 | yes |
| typed persistent effect | 1.000 [0.98, 1.00] (247/247) | >= 0.8 (lower bound >= 0.7) | yes |
| failures that leave a mark | 1.000 [0.94, 1.00] (61/61) | >= 0.6 (lower bound >= 0.45) | yes |
| later used or referenced | 0.875 [0.83, 0.91] (216/247) | >= 0.5 (lower bound >= 0.4) | yes |
| later used (event log) | 0.506 [0.44, 0.57] (125/247) | >= 0.25 | yes |
| distinct effect types | 6 | >= 3 | yes |
| effects that silently vanish | 0.000 [0.00, 0.02] (0/247) | <= 0.0 | yes |
| median turns to first use | 2.0 | <= 20 | yes |

Attempted 248; not adjudicated as this category: 0 misread by interpretation (taken as talk), 0 open attempts the offline placeholder answered (need the referee model).
Bands {'success': 86, 'partial': 100, 'failure': 61}; used by {'cause': 9, 'id': 0, 'goods': 0, 'bond': 116}; referenced 0.834 [0.78, 0.88] (206/247); observable in the act's own turn 1.000 [0.98, 1.00] (247/247).
Effect types: fulfil, promise:to_pc, relate:respect-, relate:trust+, tell, transfer:in:goods.
By family (adjudicated acts with an effect): persuade 1.000 [0.98, 1.00] (247/247).

## trade: PASS

| Gate | Measured | Threshold | Pass |
|---|---|---|---|
| adjudicated acts | 142 | >= 60 | yes |
| typed persistent effect | 0.873 [0.81, 0.92] (124/142) | >= 0.8 (lower bound >= 0.7) | yes |
| failures that leave a mark | 0.000 [0.00, 0.18] (0/18) | not gated | - |
| later used or referenced | 0.879 [0.81, 0.93] (109/124) | >= 0.5 (lower bound >= 0.4) | yes |
| later used (event log) | 0.532 [0.44, 0.62] (66/124) | >= 0.25 | yes |
| distinct effect types | 3 | >= 3 | yes |
| effects that silently vanish | 0.000 [0.00, 0.03] (0/124) | <= 0.0 | yes |
| median turns to first use | 3.0 | <= 20 | yes |

Attempted 142; not adjudicated as this category: 0 misread by interpretation (taken as talk), 0 open attempts the offline placeholder answered (need the referee model).
Bands {'success': 124, 'partial': 0, 'failure': 18}; used by {'cause': 3, 'id': 0, 'goods': 57, 'bond': 6}; referenced 0.855 [0.78, 0.91] (106/124); observable in the act's own turn 1.000 [0.97, 1.00] (124/124).
Effect types: relate:trust+, transfer:in:goods, transfer:out:goods.
By family (adjudicated acts with an effect): buy 0.873 [0.81, 0.92] (124/142).

## relationships: FAIL

| Gate | Measured | Threshold | Pass |
|---|---|---|---|
| adjudicated acts | 254 | >= 60 | yes |
| typed persistent effect | 0.862 [0.81, 0.90] (219/254) | >= 0.8 (lower bound >= 0.7) | yes |
| failures that leave a mark | 0.636 [0.49, 0.76] (28/44) | >= 0.6 (lower bound >= 0.45) | yes |
| later used or referenced | 0.635 [0.57, 0.70] (139/219) | >= 0.5 (lower bound >= 0.4) | yes |
| later used (event log) | 0.242 [0.19, 0.30] (53/219) | >= 0.25 | NO |
| distinct effect types | 10 | >= 3 | yes |
| effects that silently vanish | 0.000 [0.00, 0.02] (0/219) | <= 0.0 | yes |
| median turns to first use | 2.0 | <= 20 | yes |

Attempted 274; not adjudicated as this category: 20 misread by interpretation (taken as talk), 0 open attempts the offline placeholder answered (need the referee model).
Bands {'success': 164, 'partial': 46, 'failure': 44}; used by {'cause': 0, 'id': 1, 'goods': 0, 'bond': 52}; referenced 0.635 [0.57, 0.70] (139/219); observable in the act's own turn 0.913 [0.87, 0.94] (200/219).
Effect types: promise:to_pc, relate:affection+, relate:resentment-, relate:respect+, relate:respect-, relate:trust+, tell, transfer:in:goods, transfer:out:goods, transfer:out:item.
By family (adjudicated acts with an effect): gift 1.000 [0.95, 1.00] (68/68); perform 0.622 [0.48, 0.75] (28/45); thanks 0.360 [0.20, 0.55] (9/25); work 0.983 [0.94, 1.00] (114/116).

## combat: PENDING (blocks combat stage 1 (Wave 2))

Gates defined (docs/proposals/meaningful_outcomes_v1.md); nothing to measure until the system exists.

## magic: PENDING (blocks magic F1 (after World Genesis frameworks))

Gates defined (docs/proposals/meaningful_outcomes_v1.md); nothing to measure until the system exists.

