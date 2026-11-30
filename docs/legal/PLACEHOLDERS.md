version: 2026.11.1 | effective: [EFFECTIVE DATE] | last updated: 2026-11-11

# Placeholders and owner facts

> **DRAFT — not legal advice.** This list supports drafts that must be reviewed by a qualified lawyer in each launch jurisdiction before publication.

Every bracketed placeholder used anywhere in `docs/legal/` is listed here (a test enforces it). Items marked **decided for now** are interim operator facts, easy to change later in one search. None of them has had legal review: this game sends player text to a third-party AI model and keeps sealed safety records.

## Decided (no longer placeholders)

| Former placeholder | Value now used | Status | Note |
| --- | --- | --- | --- |
| [COMPANY LEGAL NAME] | None. "The operator": the developer, an individual developer, who is the data controller | Decided for now | No company name is published; none is invented |
| [CONTACT EMAIL] | contact@example.com (one monitored mailbox for support, legal, privacy and copyright) | Decided for now | Consider a game-specific alias later; it can forward to the same mailbox |
| [DPO/PRIVACY CONTACT] | contact@example.com; no data protection officer appointed; no EU/UK representative appointed | Decided for now | A DPO is not required for a service this size unless core activities involve large-scale monitoring or special-category data; the lawyer should confirm because of free-text input and safety logging |
| [GOVERNING LAW/VENUE] | Laws of the operator's home US state and US federal law, no conflict-of-law rules; arbitration first; home-state and federal courts if arbitration does not apply; EEA/UK consumers may sue at home | Decided for now | See the arbitration note below |
| [DMCA AGENT] | Notices to contact@example.com with good-faith and penalty-of-perjury statements; no designated agent registered | Decided for now | Registration is a gap: see [Compliance Gaps](COMPLIANCE_GAPS.md) |
| [BILLING PROVIDER] | Stripe (hosted checkout; subscription billing, receipts, refunds, fraud screening) | Decided for now | |
| Minimum age | 18 (rules/legal.json `minimum_age: 18`) | Decided by the owner, 2026-11-11 | Recorded in the [legal index](README.md) |
| Refunds | Decided by a person; local consumer law and Stripe's policies; access to period end plus 24 hours after cancelling; EEA/UK 14-day withdrawal honoured | Decided for now | |
| Change notice | At least 14 days for material changes | Decided for now | |
| Version style | `Version YYYY.MM.N`, here 2026.11.1, with effective and last-updated dates | Decided for now | |

### Why 18+ (recommendation, now decided)

The game's themes (violence with consequences, crime, prejudice between peoples, romance that fades to black) suit adults. Serving minors would bring COPPA duties for under-13s (verifiable parental consent, the amended rule's security and retention programmes), the AI model provider's extra requirements for products serving minors, the UK Online Safety Act's children's duties and California's companion-chatbot duties for known minors, plus age-appropriate design codes. Each of those is a large, ongoing cost for a one-person operator. An adults-only service avoids most of it, though it still needs a credible age gate and a process for when a minor is found (see [Compliance Gaps](COMPLIANCE_GAPS.md)).

### Arbitration versus courts (decided for now: arbitration)

| | Individual arbitration (current draft) | Courts only |
| --- | --- | --- |
| For | Lower cost per dispute; private; class-action waiver usually enforceable in the US | Simple; no provider fees; no mass-arbitration exposure; easier to explain to players |
| Against | The operator usually pays provider fees, so a coordinated "mass arbitration" can be expensive; not enforceable against EEA/UK consumers; some states scrutinise consumer arbitration clauses | Class actions possible in the US; litigation costs higher per case |
| Needs | Choice of provider and rules ([ARBITRATION PROVIDER]); a mass-arbitration protocol; lawyer review | A home-state venue clause (already drafted as the fallback) |

## Open placeholders

| Placeholder | Used in | What it needs | Recommendation |
| --- | --- | --- | --- |
| [EFFECTIVE DATE] | Every document's front line | The date the documents are first published | Set when the hosted service or first public release ships; keep at least 14 days between publication and the effective date for later versions |
| [ARBITRATION PROVIDER] | Terms of Service, section 17.3 | Named provider and rule set | AAA Consumer Arbitration Rules or JAMS Consumer Minimum Standards; ask the lawyer about NAM's mass-arbitration rules |
| [CLOUD HOST] | Privacy Policy, runbook | The hosting and storage providers for the hosted service | Name each (database host, object storage, backup storage) with their DPA status once chosen; Design v3 section 13 plans Postgres plus Cloudflare R2 and Backblaze B2 |
| [REGISTERED ADDRESS] | Copyright and DMCA Policy | A postal address for legal notices where the law requires one (DMCA designated agent, EU/UK trader identity) | A commercial mail-receiving address or registered-agent service rather than a home address |
| [CRISIS RESOURCES] | Content and Safety Policy, runbook | A short list of crisis lines by region | US 988 Suicide & Crisis Lifeline; UK and Ireland Samaritans 116 123; an international directory link; reviewed yearly |
| [SAFETY LEAD] | Law Enforcement and Reporting Policy, runbook | A person authorised in writing to review safety incidents if not the operator | The operator alone for now; name a second person before the hosted launch |
| [LEGAL COUNSEL] | Law Enforcement and Reporting Policy, runbook | A lawyer to call before reports, unsealing and breach notices | Engage counsel with US child-safety reporting and privacy experience before launch |
| [BACKUP CONTACT] | Runbook | Who acts if the operator cannot | Name one, and decide key-holder succession (see the open decisions in the [legal index](README.md)) |
