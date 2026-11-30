version: 2026.11.1 | effective: [EFFECTIVE DATE] | last updated: 2026-11-11

# Incident Response Runbook (internal)

> **DRAFT — not legal advice.** This is an internal operating procedure prepared for review. It must be reviewed by a qualified lawyer before it is relied on. Timelines that come from law are marked; confirm them for each launch jurisdiction.

This runbook covers three kinds of reportable incident:

- **Type A — child safety:** an incident in the most serious safety category (sexual content involving minors), or anything suggesting a real child is at risk.
- **Type B — imminent harm:** text indicating a credible, imminent threat to a real person (including the player).
- **Type C — data breach:** unauthorised access to, or loss of, personal data.

## Roles

| Role | Who |
| --- | --- |
| Incident lead | The operator, or [SAFETY LEAD] if authorised in writing |
| Key holder | The operator, personally (the only person who can unseal) |
| Lawyer | [LEGAL COUNSEL] — call first, before any report, disclosure or unsealing, unless a life is at immediate risk |
| Backup contact | [BACKUP CONTACT] |

## First hour (all types)

1. **Do not look at sealed text, do not copy it, do not forward it.** Do not search for, download or share any apparent abuse material. Work from the category, hash and context.
2. Open an incident record: time noticed, who noticed, incident identifier, type, what is known.
3. **Preserve.** Put a legal hold on the campaign, the safety log entries, the sealed ciphertext and the relevant server logs, so no scheduled deletion removes them.
4. If a campaign or account is still active and the risk continues, lock it (administrators can lock without unsealing).
5. **Call the lawyer.** Record the time and the advice.
6. If someone's life is in immediate danger (Type B): call emergency services in the relevant place first, then the lawyer.

## Type A — child safety

1. With the lawyer, decide whether the facts are an apparent violation that 18 U.S.C. § 2258A requires reporting (the duty is to report "as soon as reasonably possible" after actual knowledge), or a matter for a voluntary report, or neither. Record the decision and the reasons.
2. If a report will be made and needs the typed text: follow the logged unsealing procedure in the [Law Enforcement and Reporting Policy](LAW_ENFORCEMENT_AND_REPORTING_POLICY.md), Part B3. Log before unsealing.
3. Report through the NCMEC CyberTipline using the operator's registered electronic service provider account (see [Compliance Gaps](COMPLIANCE_GAPS.md): registration must be done before launch). Include only what the law permits and the report needs.
4. Record the report reference. Preserve the report contents and related records for **at least 1 year** (law), in secure storage with access limited to compliance, and longer if asked.
5. Do not tell the player about the report unless the lawyer advises it is allowed.
6. Decide on account action (closure is decided by a person) and record it.
7. Outside the US: ask the lawyer whether the equivalent authority must or should be notified.

## Type B — imminent harm

1. Emergency services first if there is immediate danger; then the lawyer.
2. Disclose only what is needed to address the emergency (Law Enforcement and Reporting Policy, A3); record what was disclosed, to whom and why.
3. If the person at risk may be the player: the game should show crisis resources ([CRISIS RESOURCES]); do not try to counsel.

## Type C — data breach

1. Contain: revoke credentials, isolate systems, rotate keys. Do not destroy evidence.
2. Assess: what data, how many people, which jurisdictions, whether it was encrypted and whether the keys were exposed.
3. **Timelines (law):** where the EU/UK GDPR applies, notify the supervisory authority within **72 hours** of becoming aware, unless the breach is unlikely to result in a risk to people; tell affected people without undue delay if the risk is high. US state laws require notice to affected residents, and in some states the Attorney General, without unreasonable delay; the lawyer confirms which apply.
4. Tell processors and partners whose data or systems are involved (cloud host, Stripe, the AI model provider) and check what they must do.
5. Write the notices with the lawyer: what happened, what data, what we did, what people should do, contact.

## Afterwards (all types)

1. Close the incident record with a timeline, decisions and evidence locations.
2. Lift legal holds only when the lawyer confirms.
3. Review within 14 days: what to change in the game, the safety checks or this runbook.
4. Count the incident for the transparency summary (Law Enforcement and Reporting Policy, A7).

## Contacts (fill in before launch)

- Lawyer: [LEGAL COUNSEL]
- Safety lead: [SAFETY LEAD]
- Backup contact: [BACKUP CONTACT]
- NCMEC CyberTipline: reporting via the registered ESP account
- Cloud host security contact: [CLOUD HOST]
- Stripe support: through the Stripe dashboard
- Operator mailbox: contact@example.com

Related: [Data Retention Schedule](DATA_RETENTION_SCHEDULE.md), [Privacy Policy](PRIVACY_POLICY.md).
