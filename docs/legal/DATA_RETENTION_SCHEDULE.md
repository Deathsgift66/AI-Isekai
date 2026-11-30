version: 2026.11.1 | effective: [EFFECTIVE DATE] | last updated: 2026-11-11

# Data Retention Schedule

> **DRAFT — not legal advice.** This document is a draft prepared for review. The periods below are proposed defaults; they must be confirmed by a qualified lawyer in each launch jurisdiction before they are published or relied on.

This schedule says how long each kind of data is kept and what happens at the end. It supports the [Privacy Policy](PRIVACY_POLICY.md). "Legal hold" means a record named in a legal demand, a preservation request, an open dispute or an investigation is kept until the hold ends, whatever the period below.

| Data | Kept for | Then | Why this period |
| --- | --- | --- | --- |
| Campaign: events, scenes shown, typed text, character, settings | While the plan is active; after a plan lapses, 24 months (notices about 90 and 30 days before; export offered) | Deleted; its encryption key is destroyed so backups become unreadable | The game is a long-running persistent world (owner ruling, 24 months after lapse) |
| Campaign the player deletes | Deleted within 30 days of the request | Key destroyed; backups roll off within 35 days | Time to complete deletion safely |
| Free (trial) campaign with no plan | 24 months after last play | Deleted | Same rule as a lapsed plan |
| Offline campaign files | On the player's own computer; we never receive them | The player decides | We do not hold them |
| Account data | While the account exists, then 30 days | Deleted | Allows recovery of a mistaken closure |
| Consent records (versions accepted, time, exact affirmative, age confirmation) | While the account exists, then 6 years | Deleted | To show what was agreed if a claim is made |
| Billing and payment records | 7 years after the transaction | Deleted | Tax and accounting duties (period to be confirmed per jurisdiction) |
| Usage ledger (turns, allowance, model costs) | 24 months; summaries needed for billing disputes follow the billing period above | Deleted or aggregated | Allowance disputes and cost control |
| Raw AI model responses | Up to 7 days, then reduced to what the scene needs | Compacted | Debugging; the scene text is kept with the campaign |
| Model provider copies | Under the provider's own API data retention policy | Deleted by the provider | Set by the provider's terms |
| Server and device logs | 30 days | Deleted | Security and debugging |
| Security incident records | 12 months after the incident closes | Deleted | Investigating repeat attacks |
| Player reports (`/flag`, `/correct`) | With the campaign | With the campaign | Part of the player's own world |
| Support emails | 2 years after the last message | Deleted | Follow-up questions |
| Appeals and their outcomes | 2 years after the decision | Deleted | Consistency of decisions |
| Safety log entries (category, hash, context, action) | 2 years after the incident or until the account closes, whichever is later | Deleted | Detecting repeated attempts; appeals |
| Sealed typed text of a safety incident, not reported | 180 days | Destroyed (ciphertext deleted) | Time to review, appeal or receive a legal request |
| Sealed text and related records of an incident reported to NCMEC or another authority | At least 1 year after the report (18 U.S.C. § 2258A(h)); longer on request or legal hold | Destroyed, with a log entry | Legal preservation duty |
| Unsealing log | Permanently | Kept | Tamper-evident accountability; contains no sealed text |
| Legal requests, responses, emergency disclosures, reports made | 5 years | Deleted | Accountability and transparency reporting |
| Records about a player found to be under 18 | Account and campaigns deleted within 30 days; safety records only as the law requires | Deleted | Children's data minimisation |
| Backups | Overwritten within 35 days | Expired | Disaster recovery |

## How deletion works

Each hosted campaign is encrypted with its own key. Deleting the campaign destroys the key, so every copy, including backups and any second storage provider, becomes unreadable at once; the encrypted copies then expire on their normal schedule. A player's export (see the Privacy Policy) can be requested before deletion.

Contact: contact@example.com
