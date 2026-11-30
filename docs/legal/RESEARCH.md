version: 2026.11.1 | effective: [EFFECTIVE DATE] | last updated: 2026-11-11

# Research behind the legal drafts

> **DRAFT — not legal advice.** Research notes gathered on 2026-11-11 to shape drafts that must be reviewed by a qualified lawyer in each launch jurisdiction. Clauses were paraphrased to learn their shape; no text was copied. Where a source could not be read directly, this is said, and the point is marked **unverified**.

**How each source was read.** Opened and read directly: the NovelAI, Hidden Door and Riot Games terms; Anthropic's Usage Policy and Commercial Terms; AI Dungeon's moderation FAQ; 18 U.S.C. § 2258A; EU AI Act Article 50. Everything else comes from search-result summaries of the cited pages or from general knowledge, and should be re-read before it is relied on.

## 1. Comparable products

| Product | Source | What we learned (paraphrased) | Used in |
| --- | --- | --- | --- |
| AI Dungeon (Latitude) — moderation | https://help.aidungeon.com/faq/how-does-content-moderation-work | Private single-player play is not moderated by humans and carries no penalties; the AI itself has hard limits against sexualising minors; several candidate responses are generated and a failing one is replaced; published content follows community guidelines; disputes go to a human on request. | Content policy: "you are never penalised for what the AI wrote"; refusal before narration; appeal to a person |
| AI Dungeon — 2021 history | https://archive.techdirt.com/articles/20211117/15225347965/content-moderation-case-study-game-developer-deals-with-sexual-content-generated-users-own-ai-2021.shtml ; https://www.theregister.com/2021/04/30/ai_dungeon_filter_vulnerabilities/ ; https://www.vice.com/en/article/text-adventure-game-community-in-chaos-over-moderators-reading-their-erotica | The model provider required action after players generated sexual content involving children; the first keyword filter over-blocked innocent text; human reading of private stories caused a privacy backlash and was ended in August 2021. Lesson: say plainly and in advance who can read what; prefer narrow, well-defined absolute lines over broad keyword filters; never rely on staff reading private stories. | Sealed evidence; "no human reads your story in normal operation"; AI Disclosure |
| AI Dungeon — data | https://help.aidungeon.io/dataset-publication-faq | Session data entered a dataset only for players who opted in, with a toggle. | Training opt-in, default off |
| Latitude Terms | https://latitude.io/terms | Could not be read (script-rendered page); a support statement reported by press says users own what they create. **Unverified.** | — |
| NovelAI (Anlatan) Terms | https://novelai.net/terms | 18+ and able to contract; user keeps rights in content and the operator claims no ownership; stored stories encrypted with a key derived from the user's credentials; no logging of request content without consent; cancel stops the next charge with access to period end; no refunds unless granted; 45 days after a subscription ends to export; Delaware law; no arbitration clause. | 18+; ownership and assignment of output; export window idea; retention notices |
| Character.AI — under-18 changes | https://fortune.com/2025/10/29/character-ai-ban-children-teens-chatbots-regulatory-pressure-age-verification-online-harms ; https://www.engadget.com/ai/characterai-to-ban-teens-from-talking-to-its-chatbots-180027641.html | In October 2025 it announced the end of open-ended chat for under-18s by late November 2025, with an "age assurance" system combining its own signals and a third-party verifier, falling back to ID or face checks. Prompted by lawsuits and regulators. Whether the cutoff was fully implemented is **unverified**. Lesson: age gating is a central risk for AI role-play; adults-only from day one is cheaper than retrofitting. | 18+ decision; G1 |
| Character.AI — terms and guidelines | https://character.ai/tos ; https://support.character.ai (community guidelines) | Pages could not be read directly (script-rendered / access refused). Third-party summaries (https://conductatlas.com/platform/characterai/characterai-community-guidelines/) describe bans on content promoting self-harm, sexual content involving minors and real-world violence, with storytelling encouraged otherwise. **Unverified.** | Shape of "welcome / never" lists |
| Replika (Luka) — regulator | https://www.edpb.europa.eu/news/ai-italian-supervisory-authority-fines-company-behind-chatbot-replika_en | Italy's data protection authority fined the developer EUR 5 million (decision April 2025) for no valid legal basis, an inadequate privacy notice, and no age verification despite claiming to exclude minors. Lesson: an adults-only claim needs a working gate; the privacy policy must name legal bases per purpose. | Privacy Policy section 4; G1 |
| Hidden Door Terms | https://www.hiddendoor.co/terms | 13+ with guardian consent; user keeps ownership and grants a licence to host and promote; output may be inaccurate and must not be passed off as human-made; prohibited-content list (sexualising minors, self-harm promotion, real-person harassment, crime); separate subscriber terms; AAA individual arbitration with notice period, small-claims carve-out and 30-day opt-out; New York law; one-year claim limit; liability cap. | Separate subscription terms; opt-out; small-claims carve-out |
| Friends & Fables | https://help.fables.gg/articles/8383606-community-and-content-guidelines-introduction | Current terms not retrieved; only a guidelines introduction. **Unverified.** | — |
| Riot Games Terms (major online game) | https://www.riotgames.com/en/terms-of-service | Virtual content is licensed, not owned, has no monetary value and cannot be cashed out; no account sharing; bans on bots, scraping and circumventing protections; graded penalties and appeals through support; changes to the game without liability; Americas: individual arbitration after a notice period, 30-day opt-out, small-claims and IP carve-outs; EEA/UK under their own law with consumer protections. | Terms sections 7, 11, 13, 17 |
| Anthropic Usage Policy (model provider) | https://www.anthropic.com/legal/aup | Applies to end users of products built on its models. Universal standards include child safety (minors defined as under 18; possible reporting), weapons, cyber attacks, violent and hateful content, self-harm promotion, privacy violations, platform abuse including unauthorised jailbreaking, and sexually explicit content. Consumer-facing chatbots must disclose AI interaction at least at the start of each session or in the interface. Products serving minors need extra safeguards. The page states an effective date of 12 November 2026. | Terms section 7 pass-down; absolute lines; AI notice on every resume; fade-to-black |
| Anthropic Commercial Terms | https://www.anthropic.com/legal/commercial-terms | The customer and its users must follow the Usage Policy; the customer owns outputs (rights assigned); no training on customer content; a data processing addendum is incorporated; customers must tell users that outputs may be inaccurate; customer indemnifies for its users' inputs and policy breaches. | Terms 6.4, 6.5, 8; Privacy section 5; AI Disclosure |
| Anthropic guidance on minors | https://support.claude.com/en/articles/9307344-responsible-use-of-anthropic-s-models-guidelines-for-organizations-serving-minors ; https://support.claude.com/en/articles/15591275-child-safety-guidance-for-developers | Products letting minors use the models must add safeguards; all developers must follow the child-safety prohibition. Read through search summaries only. | 18+ decision |

## 2. Governing law at overview level

### 2.1 Children and age

- **US COPPA** (FTC rule amended April 2025, in force June 2025, compliance by 22 April 2026): https://www.federalregister.gov/documents/2025/04/22/2025-05904/childrens-online-privacy-protection-rule . Applies to services directed to under-13s or with actual knowledge of collecting their data. For this product: adults-only, not directed to children; if a child is found, delete their data. Lawyer: confirm the age gate design does not invite under-13s to lie (neutral age question rather than a pre-ticked box).
- **Age assurance trends**: UK and some US states require "highly effective" age checks for pornographic services; this game has none, but the lawyer should confirm the self-declaration gate is adequate per market.

### 2.2 Child sexual exploitation reporting (18 U.S.C. § 2258A)

Source: https://www.law.cornell.edu/uscode/text/18/2258A

- A provider must report to the NCMEC CyberTipline as soon as reasonably possible after obtaining actual knowledge of facts or circumstances indicating an apparent violation of the listed federal offences (child sexual abuse material, sex trafficking of children, enticement of a child). Reporting planned or imminent violations is optional.
- A report is treated as a preservation request: contents kept for **1 year** (raised from 90 days by the 2024 REPORT Act), may be kept longer voluntarily; stored securely following the current NIST Cybersecurity Framework; access limited to what compliance needs.
- Knowing and wilful failure to report: fines up to US$600,000 (first) and US$850,000 (later) for providers under 100 million monthly users.
- The law does not require monitoring or scanning.
- **For this product**: the game is text-only. The CSAM offences centre on visual depictions, so a player's typed sexual text about a fictional minor may not be "apparent child pornography" under federal law, while text that reveals a real child at risk, or enticement, could trigger the duty. Whether to report text-only incidents voluntarily, and the equivalent duties in the UK and EU (where some written material can itself be unlawful), is a **lawyer decision**. Staff must never view or redistribute suspected material outside the lawful channel; the sealing design supports that.
- **Registration**: NCMEC requires providers to register as an electronic service provider before reporting (https://www.missingkids.org/cybertiplinedata). The current registration route was seen only on secondary sources. **Unverified.**

### 2.3 Section 230

47 U.S.C. § 230 (https://www.law.cornell.edu/uscode/text/47/230) shields providers from liability as publisher of information provided by another content provider, and protects good-faith moderation. For this product: it may cover the player's own text but probably not narration the game's own AI system writes, which a court may treat as the operator's content; recent cases against AI companion services have not been dismissed on that ground. **Unverified in this session; lawyer to assess.** The drafts therefore do not rely on section 230 and instead disclaim accuracy and keep output inside an adults-only fiction frame.

### 2.4 US state privacy and chatbot laws

- **California CCPA/CPRA** (https://oag.ca.gov/privacy/ccpa): applies above a revenue threshold or 100,000 consumers or a large share of revenue from selling data; requires a notice at collection, categories, purposes, retention, no sale/share statement and rights. Probably not yet applicable to a one-person operator; the drafts follow it anyway.
- **California SB 243 companion chatbots** (in force 1 January 2026; https://skadden.com/insights/publications/2025/10/new-california-companion-chatbot-law): disclosure, self-harm protocols, extra duties for known minors, annual reports from July 2027, private right of action; a video-game exclusion applies under conditions. Exact protocol text **unverified**; lawyer to decide whether this game is in scope.

### 2.5 GDPR and UK GDPR

Sources: https://eur-lex.europa.eu/eli/reg/2016/679/oj ; https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/

- Lawful bases per purpose (Art. 6): contract for running the game, legitimate interests for safety and security, legal obligation for reporting and tax, consent for training.
- Special-category data (Art. 9) can appear in free text a player types; the drafts discourage it and do not process it for its meaning. Whether an Art. 9 condition is still needed is a lawyer decision.
- Rights (Art. 15–22) including portability (the world export) and human review of automated decisions (Art. 22).
- DPIA (Art. 35): likely triggered by innovative AI processing of free text plus automated safety decisions.
- Transfers (Chapter V): US recipients; EU-US Data Privacy Framework if certified, otherwise standard contractual clauses.
- Representative (Art. 27) if offering to EU/UK residents without an establishment there.
- Children (Art. 8): not relevant to an 18+ service except for handling discovered minors.
- Enforcement example: the Replika fine (section 1).

### 2.6 EU Digital Services Act

Source: https://eur-lex.europa.eu/eli/reg/2022/2065/oj ; Art. 19 text https://www.springlex.eu/en/packages/dsa/dsa-regulation/article-19/

A service storing information provided by its users is a hosting service even if nothing is published; "online platform" duties apply only where content is disseminated to the public, and micro/small enterprises are exempt from most of those (Art. 19). Hosting duties (contact points, legal representative, terms content, notice-and-action, statements of reasons) would still apply if offered in the EU. Applicability of Art. 11–17 to this single-player design was inferred from the structure of the Regulation, not confirmed by a source read in this session. **Lawyer to confirm.**

### 2.7 UK Online Safety Act

Ofcom's open letter of November 2024 (summary https://www.insideprivacy.com/artificial-intelligence/ofcom-explains-how-the-uk-online-safety-act-will-apply-to-generative-ai/): chatbots are in scope where users can share AI output with other users, where users can create bots for others, as search services, or as services that can generate pornography. A private single-player game appears out of scope; any sharing feature changes that. Reports from 2026 indicate the government intends to widen coverage of chatbots; **status unverified**.

### 2.8 EU AI Act transparency (Art. 50)

Sources: https://artificialintelligenceact.eu/article/50/ ; https://www.goodwinlaw.com/en/insights/publications/2026/08/alerts-technology-dpc-eu-ai-act-transparency-obligations-now-in-force

People must be told they are interacting with an AI system unless it is obvious, at the latest at first interaction, in an accessible way; providers of generative systems must mark output as AI-generated in machine-readable form. Applicable from 2 August 2026; the Digital Omnibus reportedly gave systems already on the market until 2 December 2026 for marking only. Secondary sources; **dates to be confirmed** against the Official Journal. For this product: the opening notice and per-session AI line meet the first duty; machine-readable marking of exports is a gap (G13).

### 2.9 Subscriptions and consumer law

- **US ROSCA** (15 U.S.C. § 8403) still requires clear disclosure of material terms before billing, express informed consent and a simple way to stop recurring charges. The FTC's click-to-cancel rule was vacated by the Eighth Circuit in July 2025 (https://www.cooley.com/news/insight/2025/2025-07-11-click-to-cancel-just-got-cancelled-eighth-circuit-vacates-entirety-of-ftcs-negative-option-rule).
- **California automatic renewal law** (Bus. & Prof. Code § 17600 ff., amended by AB 2863 from July 2025): clear disclosures, affirmative consent, online cancellation, reminders. Details **unverified** in this session.
- **EU/UK 14-day withdrawal** (Consumer Rights Directive 2011/83/EU as amended; UK Consumer Contracts Regulations 2013): for services started early at the consumer's request, a proportionate payment is due; for digital content, the right is lost once supply starts with prior consent and acknowledgement. The owner has decided to honour the 14-day right.
- **Refunds**: decided by a person; Stripe's policies apply.

### 2.10 Copyright: DMCA notice and takedown

17 U.S.C. § 512(c) (https://www.law.cornell.edu/uscode/text/17/512) and the Copyright Office's designated agent directory (https://www.copyright.gov/dmca-directory/). Safe harbour requires a registered agent, a notice-and-takedown process, counter-notices and a repeat-infringer policy. Registration fee and three-year renewal are from general knowledge, **not re-checked** in this session.

### 2.11 Accessibility and app stores

- WCAG 2.2 (https://www.w3.org/TR/WCAG22/); European Accessibility Act (Directive 2019/882) applies to e-commerce services from 28 June 2025, with a microenterprise exemption for services.
- Apple App Review Guidelines and Google Play's AI-generated content policy (in-app reporting of offensive AI output) — **not re-read** in this session; check before any store submission.

## 3. Main lessons applied

1. **Adults only, with a real plan for minors.** Every AI role-play service that served teens has faced regulators or lawsuits; an 18+ claim without a gate was itself a finding against Replika.
2. **Say exactly who can read what.** AI Dungeon's crisis came from staff reading private stories. Our design keeps stories unread and seals the only text that might ever need to be read.
3. **Narrow absolute lines, refused before narration,** rather than broad keyword filters that block innocent play.
4. **Opt-in training.** Default-on training is a common complaint in the category; the model provider already does not train on API traffic.
5. **Virtual items have no cash value,** and refunds follow consumer law, not a blanket "no refunds".
6. **Separate documents** (subscription terms, content policy, AI disclosure) are easier to keep accurate than one long contract.
7. **Disclose the AI at the start of every session,** as the model provider's policy and the EU AI Act require.
