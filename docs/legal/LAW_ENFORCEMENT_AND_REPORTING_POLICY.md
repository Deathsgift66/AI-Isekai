version: 2026.11.1 | effective: [EFFECTIVE DATE] | last updated: 2026-11-11

# Law Enforcement and Reporting Policy

> **DRAFT — not legal advice.** This document is a draft prepared for review. It must be reviewed by a qualified lawyer before it is published or relied on. Part A is public. Part B is the internal procedure and is published so players can see how sealed records are handled; it names no secrets. The safety log and sealing described here are being built (see [Compliance Gaps](COMPLIANCE_GAPS.md)); until they exist, this policy states the commitments they must meet.

## Part A — public policy

### A1. What we hold

For each player we may hold account data, their worlds (including the text they typed), billing records, logs and safety records, as described in the [Privacy Policy](PRIVACY_POLICY.md). Safety records consist of a category, a fingerprint (hash), limited context and, separately, the **sealed** typed text of an attempt to cross an absolute line. Sealed text is encrypted with a public key; the private key is held offline by the operator personally and is not on any server.

### A2. Requests from authorities

- We disclose player data to government or law enforcement only when we are legally required to (for example by a subpoena, court order or warrant valid in the United States, or a request under an applicable international legal assistance process), or in an emergency described in A3.
- Requests for the **content** of a player's world or of sealed text need a search warrant or the equivalent the law requires for content. Requests for basic account information need at least a valid subpoena or equivalent.
- We check every request for validity and scope and disclose only what it lawfully covers. We push back on requests that are unclear, too broad or not legally valid.
- **Preservation.** On a valid preservation request we preserve the records it names for 90 days, extendable for another 90 days on renewed request, pending legal process.
- Send requests to contact@example.com with "Legal request" in the subject, from an official address.

### A3. Emergencies

If we believe in good faith that there is an emergency involving danger of death or serious physical injury to a person, we may disclose information without legal process to the extent the law allows, limited to what is needed to address the emergency. We record each emergency disclosure and the reason.

### A4. Reports we make ourselves

- **Child sexual exploitation.** When we have actual knowledge of facts or circumstances that are an apparent violation of US federal law on child sexual abuse material, sex trafficking of children or enticement of a child, we report to the National Center for Missing & Exploited Children (NCMEC) CyberTipline as soon as reasonably possible, as US law requires. When an incident in the most serious category does not clearly meet that legal test (for example purely fictional text with no indication of a real child), a person decides, with legal advice, whether a voluntary report is appropriate.
- **Imminent harm.** If a player's text indicates a credible, imminent threat to a real person, we may report it to the appropriate authority.
- Outside the US, we report to the equivalent authority where the law requires.

### A5. Telling players

We tell a player about a request for their data before disclosing it, unless the law forbids it, a court orders us not to, it would endanger someone or an investigation, or the request concerns child sexual exploitation. Where we could not tell them in advance, we tell them afterwards when the restriction ends, where the law allows.

### A6. What we never do

- We never view, copy or forward sealed material, or any apparent child sexual abuse material, except through the lawful reporting channel or the logged procedure in Part B.
- We never share safety records with other players, the public, advertisers or AI model trainers.
- We never open sealed text to satisfy curiosity, to review a routine moderation decision, or for any purpose not listed in B2.

### A7. Transparency

As an option the operator intends to take up once the hosted service runs, we will publish a yearly summary: the number of legal requests received and answered, preservation requests, emergency disclosures, reports to NCMEC and other authorities, and the number of times sealed text was opened, by reason. Numbers below a small threshold may be shown as a range to protect players.

## Part B — internal procedure

### B1. Roles

| Role | Who | Responsibilities |
| --- | --- | --- |
| Key holder | The operator, personally | Holds the offline private key; is the only person who can unseal |
| Safety reviewer | The operator, or a person authorised in writing ([SAFETY LEAD]) | Reviews flagged incidents using category, hash and context only |
| Legal counsel | [LEGAL COUNSEL] | Advises before any unsealing, report or disclosure, except where waiting would risk a life |

Administrators of the hosted service can see category, hash and context, can lock campaigns and look up accounts and usage. They cannot unseal and must not attempt to.

### B2. When sealed text may be opened

Only for one of these reasons:

1. to make a report the law requires (for example to NCMEC under 18 U.S.C. § 2258A) or a voluntary report decided under A4;
2. to comply with a valid warrant, court order or equivalent legal demand that covers it;
3. to establish, exercise or defend legal claims, including an appeal the player asks in writing to have reviewed against the text;
4. in an emergency under A3.

### B3. The logged procedure

1. **Decide in writing.** The safety reviewer opens an unsealing request stating the incident identifier, the reason (one of B2), the legal basis and who asked. Legal counsel confirms the request unless the emergency exception applies.
2. **Log first.** Before unsealing, an entry is appended to the tamper-evident unsealing log: incident identifier, hash, reason, requester, approver, date and time. The log is hash-chained so that any later change or deletion is detectable; it is never edited, only appended to.
3. **Unseal offline.** The key holder unseals on an offline device, checks that the text matches the recorded hash, and does not copy the text anywhere except into the report or disclosure being made.
4. **Use only for the stated reason.** The text goes only into the report or disclosure named in step 1, through the official channel (for NCMEC, the CyberTipline reporting system).
5. **Close the entry.** A second log entry records what was done (report made, reference number if any, disclosure made) and that the working copy was destroyed.
6. **Preserve.** After a report to NCMEC, the report's contents and related records are preserved for at least 1 year, in a secure location with access limited to what compliance needs, following current NIST cybersecurity guidance, and longer if the authorities ask or a legal hold applies.
7. **Review.** Every unsealing is reviewed afterwards against this procedure; any deviation is recorded and fixed.

### B4. Key custody

The private key is stored offline, never on a server or in source control. A sealed, dated backup of the key is kept in a separate secure location. Who may hold the key if the operator cannot act is an open decision recorded in the [legal index](README.md).

### B5. Records

Legal requests, our responses, emergency disclosures and reports are kept for 5 years. The unsealing log is kept permanently; it contains no sealed text. See the [Data Retention Schedule](DATA_RETENTION_SCHEDULE.md).

### B6. Incidents

A reportable incident is handled with the [Incident Response Runbook](INCIDENT_RESPONSE_RUNBOOK.md).
