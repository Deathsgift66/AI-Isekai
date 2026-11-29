version: 2026.11.1 | effective: [EFFECTIVE DATE] | last updated: 2026-11-11

# Legal documents

> **DRAFT — not legal advice.** Every document in this folder is a draft. None has been reviewed by a lawyer. They must be reviewed by a qualified lawyer in each launch jurisdiction before publication. Nothing here claims certification or compliance.

These documents ship with the game and are shown in it: `/legal` lists them, `/terms`, `/privacy`, `/rules` and `/ai` show them page by page, and a new story cannot start until the player accepts the Terms and the Privacy Policy and confirms they are 18 or older (`runtime/legal.py`, `rules/legal.json`). They will also be published on a website later.

## Index

Player-facing (accepted or shown in the game):

| Document | In game | Accepted at start |
| --- | --- | --- |
| [Terms of Service](TERMS_OF_SERVICE.md) | `/terms` | Yes |
| [Privacy Policy](PRIVACY_POLICY.md) | `/privacy` | Yes |
| [Content and Safety Policy](CONTENT_AND_SAFETY_POLICY.md) | `/rules` | Part of the Terms |
| [AI Disclosure](AI_DISCLOSURE.md) | `/ai` | Shown in the opening notice |
| [Subscription and Refund Terms](SUBSCRIPTION_AND_REFUND_TERMS.md) | `/legal subscription` | Part of the Terms (when paying) |
| [Copyright and DMCA Policy](COPYRIGHT_DMCA_POLICY.md) | `/legal copyright` | Part of the Terms |
| [Cookie Notice](COOKIE_NOTICE.md) | `/legal cookies` | — |
| [Law Enforcement and Reporting Policy](LAW_ENFORCEMENT_AND_REPORTING_POLICY.md) | `/legal law` | — |
| [Data Retention Schedule](DATA_RETENTION_SCHEDULE.md) | `/legal retention` | — |

Internal and supporting:

- [Incident Response Runbook](INCIDENT_RESPONSE_RUNBOOK.md) — internal procedure for reportable incidents.
- [Placeholders](PLACEHOLDERS.md) — every open placeholder and every owner fact used, with recommendations.
- [Compliance Gaps](COMPLIANCE_GAPS.md) — duties the software or operator does not yet meet.
- [Research](RESEARCH.md) — comparable products and the governing law, with sources.

## Status

DRAFT, version 2026.11.1, not published, effective date open. Each document's first line carries its version, effective date and last-updated date; the game records the sha256 of each accepted text.

## Decided

| Item | Decision | By |
| --- | --- | --- |
| Minimum age | **18+, adults only.** `rules/legal.json` `minimum_age: 18`; the opening asks the player to confirm they are 18 or older; every player document says so. Being 18+ does not change the absolute lines. | Owner, 2026-11-11 |
| Operator facts | For now: an individual developer, the data controller; no company name or address published; contact contact@example.com; no DPO; no EU/UK representative | Owner, 2026-11-11 (decided for now) |
| Governing law and disputes | the operator's home-state and US federal law; informal resolution first (30 days); individual arbitration with small-claims alternative and 30-day opt-out; home-state courts as fallback; EEA/UK consumers may sue at home; class waiver as far as the law permits | Owner, 2026-11-11 (decided for now) |
| Billing | Stripe | Owner (decided for now) |
| Refunds | Decided by a person under local law and Stripe policy; access to period end plus 24 hours; EEA/UK 14-day withdrawal honoured | Owner (decided for now) |
| Change notice | At least 14 days for material changes; in-game summary and re-acceptance before the next turn | Owner (decided for now) |
| Content | Mature themes yes; adult intimacy and gore fade to black; absolute lines as in the Content and Safety Policy | Owner (earlier rulings) |
| Evidence | Staff see category, hash and context; typed text sealed with a public key; private key offline with the operator; every unsealing in a tamper-evident log | Owner (earlier rulings) |
| Training | Only with opt-in; off by default (Design v3 section 12) | Owner (earlier rulings) |

## Open owner and lawyer decisions

1. **Effective date** and where the documents are first published.
2. **Arbitration provider** and rules, fee allocation and a mass-arbitration protocol — or a switch to courts only (pros and cons in [Placeholders](PLACEHOLDERS.md)).
3. **When text-only incidents are reported.** US § 2258A centres on visual material; decide when a text-only absolute-line incident is a mandatory report, a voluntary report, or neither, and the equivalents in the UK and EU.
4. **Unsealing governance**: whether a second person must witness, who holds the key if the operator cannot act, how the key is backed up.
5. **Age assurance** beyond self-declaration, per market.
6. **Launch jurisdictions**: US only first, or EU/UK too (see the checklist below).
7. **Strike policy**: how many attempts lead to a cooling-off, a lock or account closure, per category.
8. **Retention periods**: the proposed defaults in the [Data Retention Schedule](DATA_RETENTION_SCHEDULE.md), especially 180 days for unreported sealed text and 6 years for consent records.
9. **Lawful basis** for safety logging and sealed evidence under the GDPR, and whether free-text special-category data needs an Art. 9 condition.
10. **Companion-chatbot laws** (California SB 243 and similar): whether the video-game exclusion applies.
11. **Postal address** for legal notices and the DMCA agent.
12. **Transparency report**: commit to it or keep it optional.
13. **Cloud host**, email provider and their DPAs.
14. **Crisis resources** list by region.
15. **Whether to offer training opt-in at all.**
16. **Liability cap** amount (drafted as the greater of 12 months' fees and US$50).

## Jurisdiction checklist for launch

### Option 1: US only first (recommended)

- [ ] Lawyer review of all documents under the operator's home-state and US federal law
- [ ] Effective date set; documents published at stable URLs; old versions archived
- [ ] NCMEC electronic service provider registration and reporting account (gap G4)
- [ ] DMCA designated agent registered, with a postal address (G5, G6)
- [ ] Stripe checkout with auto-renewal disclosures, affirmative consent, online cancellation and reminders (G11)
- [ ] Safety pipeline matches the documents (G3); unsealing procedure rehearsed; key custody settled (G19)
- [ ] Age gate decision (G1) and the minor-found procedure (G2)
- [ ] Processor terms accepted: Anthropic, Stripe, cloud host (G7)
- [ ] Data-rights request handling (G9) and account-level consent records (G10)
- [ ] Companion-chatbot law decision (G16); crisis resources (G17)
- [ ] Breach readiness (G18)
- [ ] Geo-restriction or clear statement that the service is offered in the US only

### Option 2: adding the EU and UK

Everything in option 1, plus:

- [ ] GDPR/UK GDPR Art. 27 representatives, records of processing, DPIA and legitimate-interests assessment (G8, G14)
- [ ] Transfer mechanism for each US recipient
- [ ] DSA contact points, legal representative, notice-and-action and statements of reasons as they apply to a hosting service (G14)
- [ ] UK Online Safety Act scope check, especially before any sharing feature (G15)
- [ ] AI Act Art. 50 machine-readable marking of AI output (G13)
- [ ] 14-day withdrawal flow and model form; VAT (G11, G26)
- [ ] Trader identity and geographic address in pre-contract information (G6)
- [ ] Accessibility of the web client (G20)
