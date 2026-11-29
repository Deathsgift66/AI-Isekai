# Gameplay-quality proxies (commit 1dcce21)

**offline-narrator proxy (scripted template narrator): not model prose, not a quality score.**

Seeds q1, q2, q3; styles talker, explorer, trader, troublemaker, long_haul; turns per session {'talker': 80, 'explorer': 80, 'trader': 80, 'troublemaker': 60, 'long_haul': 160}. Rates show the pooled rate, a Wilson 95% interval and k/n; numbers show the mean over sessions with min..max. A proxy can fail a build; it cannot pass quality.

| Proxy | better | overall | talker | explorer | trader | troublemaker | long_haul |
|---|---|---|---|---|---|---|---|
| 4-gram reuse across turns | lower | 0.494 (0.30..0.62) | 0.468 (0.44..0.50) | 0.518 (0.49..0.54) | 0.587 (0.53..0.62) | 0.340 (0.30..0.40) | 0.561 (0.52..0.59) |
| template reuse (segments) | lower | 0.650 [0.63,0.67] (1240/1909) | 0.688 [0.64,0.74] (232/337) | 0.397 [0.34,0.46] (100/252) | 0.818 [0.78,0.85] (336/411) | 0.664 [0.61,0.72] (180/271) | 0.614 [0.58,0.65] (392/638) |
| NPC lines shared by 2+ NPCs | lower | 0.646 [0.60,0.69] (318/492) | 0.750 [0.65,0.83] (72/96) | n/a | 0.325 [0.26,0.40] (55/169) | 0.895 [0.81,0.95] (68/76) | 0.815 [0.75,0.87] (123/151) |
| distinct templates / segments | higher | 0.364 (0.15..0.65) | 0.312 (0.29..0.34) | 0.603 (0.57..0.65) | 0.184 (0.15..0.22) | 0.335 (0.30..0.38) | 0.386 (0.36..0.43) |
| voice gap, between minus within JSD (bits) | higher | 0.035 (-0.09..0.19) | 0.191 (0.19..0.19) | n/a | 0.027 (0.03..0.03) | 0.046 (-0.02..0.11) | -0.022 (-0.09..0.01) |
| voice ratio, between / within | higher | 4.719 (0.42..25.01) | 25.013 (25.01..25.01) | n/a | 1.534 (1.53..1.53) | 1.917 (0.61..3.23) | 0.885 (0.42..1.16) |
| NPC/faction initiated events per day | higher | 6.389 (1.00..34.00) | 3.667 (2.00..5.00) | 4.512 (1.22..7.71) | 2.667 (1.00..5.00) | 19.667 (9.00..34.00) | 1.434 (1.08..1.79) |
| spontaneous NPC/faction events per day (player not acting) | higher | 2.201 (0.00..7.47) | 1.333 (1.00..2.00) | 4.429 (1.22..7.47) | 0.333 (0.00..1.00) | 3.667 (1.00..7.00) | 1.242 (0.93..1.79) |
| initiated events touching the PC per day | higher | 0.921 (0.00..7.00) | 1.667 (1.00..2.00) | 0.148 (0.09..0.25) | 0.000 (0.00..0.00) | 2.667 (0.00..7.00) | 0.121 (0.07..0.21) |
| initiated events where the PC was | higher | 0.119 [0.08,0.17] (27/226) | 0.545 [0.28,0.79] (6/11) | 0.101 [0.05,0.18] (9/89) | 0.250 [0.07,0.59] (2/8) | 0.085 [0.04,0.18] (5/59) | 0.085 [0.04,0.18] (5/59) |
| acts with an immediate reaction | higher | 0.207 [0.18,0.24] (163/786) | 0.062 [0.03,0.13] (6/96) | 0.121 [0.06,0.23] (7/58) | 0.140 [0.10,0.19] (31/221) | 0.578 [0.50,0.66] (85/147) | 0.129 [0.09,0.17] (34/264) |
| acts with a later observable effect | higher | 0.438 [0.40,0.47] (344/786) | 0.458 [0.36,0.56] (44/96) | 0.086 [0.04,0.19] (5/58) | 0.253 [0.20,0.31] (56/221) | 0.782 [0.71,0.84] (115/147) | 0.470 [0.41,0.53] (124/264) |
| median turns to first reference | lower | 7.038 (1.00..37.00) | 6.500 (5.50..8.00) | 37.000 (37.00..37.00) | 1.000 (1.00..1.00) | 1.000 (1.00..1.00) | 9.667 (9.00..10.00) |
| memory callbacks offered per 100 turns | higher | 74.041 (31.25..96.25) | 94.167 (92.50..95.00) | 31.250 (31.25..31.25) | 92.500 (87.50..96.25) | 85.000 (83.33..86.67) | 67.290 (65.00..70.62) |
| substantive memory callbacks offered per 100 turns | higher | 57.027 (0.00..92.50) | 68.333 (58.75..85.00) | 0.833 (0.00..1.25) | 87.917 (81.25..92.50) | 77.220 (75.00..78.33) | 50.833 (47.50..54.38) |
| memory callbacks surfaced in text per 100 turns | higher | 2.723 (0.00..8.75) | 2.500 (1.25..3.75) | 0.000 (0.00..0.00) | 6.667 (5.00..8.75) | 1.110 (0.00..3.33) | 3.337 (1.88..4.38) |
| novel attempts adjudicated | higher | 0.946 [0.92,0.97] (298/315) | n/a | 0.935 [0.85,0.97] (58/62) | 1.000 [0.93,1.00] (55/55) | 0.889 [0.80,0.94] (72/81) | 0.966 [0.92,0.99] (113/117) |
| words per turn, median | n/a | 9.400 (8.00..11.00) | 9.667 (9.00..10.00) | 10.833 (10.50..11.00) | 8.333 (8.00..9.00) | 8.500 (8.00..9.00) | 9.667 (9.00..10.00) |
| dead turns | lower | 0.017 [0.01,0.02] (23/1380) | 0.000 [0.00,0.02] (0/240) | 0.017 [0.01,0.04] (4/240) | 0.017 [0.01,0.04] (4/240) | 0.050 [0.03,0.09] (9/180) | 0.013 [0.01,0.03] (6/480) |
| adjacent turns of near-equal length | lower | 0.363 [0.34,0.39] (496/1365) | 0.532 [0.47,0.59] (126/237) | 0.232 [0.18,0.29] (55/237) | 0.452 [0.39,0.52] (107/237) | 0.441 [0.37,0.51] (78/177) | 0.273 [0.23,0.31] (130/477) |
| skill points per in-game day | n/a | 5.910 (0.00..18.00) | 0.000 (0.00..0.00) | 2.812 (1.73..4.80) | 7.000 (7.00..7.00) | 16.667 (16.00..18.00) | 3.073 (2.93..3.29) |
| sessions of 3+ days flagged plateau | lower | 0.167 [0.03,0.56] (1/6) | n/a | 0.333 [0.06,0.79] (1/3) | n/a | n/a | 0.000 [0.00,0.56] (0/3) |
| sessions flagged grind | lower | 0.000 [0.00,0.39] (0/6) | n/a | 0.000 [0.00,0.56] (0/3) | n/a | n/a | 0.000 [0.00,0.56] (0/3) |

Combat: PENDING (no combat system yet; measures defined in the proposal).

## Round 5 analyser on the same pooled text (not duplicated, cross-check)

1378 turns, 18254 words; campaign repeated 4-gram share 0.9035; window mean 0.2978; voice separability 0.205; flags: window_repetition, gesture_loop, voices_merge, duplicate_text.

