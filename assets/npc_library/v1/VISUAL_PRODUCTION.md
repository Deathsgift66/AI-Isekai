# NPC visual production standard (revision 4, owner ruling 2026-11-25, DECISIONS.md NPC-10)

One recognizable person living eight moments. Exactly eight baseline assets per applicable NPC; extra art needs separate approval. This replaces the earlier ten-slot, revision-3 (happy / serious / full_body) and emotion-heavy lists. Role-specific adjustment of the default allocation is allowed.

| Slot | Id | Content |
|---|---|---|
| 01 | `master_portrait` | Primary portrait. Canonical appearance and identity, top of the head to about mid-thigh or knee, natural posture, face clearly visible: hairstyle, age, species features, signature clothing and accessories; detailed, vibrant occupational or cultural setting relevant to the character, in clean focus without competing with the face; personality shown through posture, expression and clothing. |
| 02 | `occupation` | Occupational activity: an actual duty or age/species-appropriate role, real tools, skilled action. |
| 03 | `daily_life` | Everyday life: a plausible routine independent of the player, distinct from work and hobbies. |
| 04 | `personal_hobby` | Personal interests: an established hobby, private routine or preference; no invented history. |
| 05 | `emotional` | Emotional variation: a character-specific emotion in the same person, not a generic expression sheet. |
| 06 | `social_environmental` | Social environment: the NPC in their own social or environmental context; alone if appropriate; no invented named relationships or events. |
| 07 | `alternative_appearance` | Alternative appearance: clothing or situational variation (season, festival, travel, off-duty); `wardrobe_change_reason` required. |
| 08 | `signature_scene` | Signature scene: one memorable moment that represents the personality; hypothetical canon is marked as such. |

Minors: every slot PG (DECISIONS.md NPC-11). Animal and nonhumanoid forms use anatomy-appropriate content.

## Production gate

1. Profile complete and reviewed first (staged completion, NPC-02). Images are not generated yet; prompts are authored with the profile. Do not invent hobbies or relationships to fill slots; distinguish established routines from hypothetical scenes (`life_basis`).
2. Generate only the primary (01). Review the actual image for face, hairstyle, anatomy, age, clothing, accessories, species and style.
3. Persist the primary in R2 and bind an independent approval record to NPC id, revision, variant id, profile SHA-256, style SHA-256, bucket, object key, image SHA-256, reviewer, timestamp and decision. Stale, rejected or revoked records fail. A generator cannot self-approve.
4. The seven others (02-08) take the exact approved primary bytes as direct visual reference. Never substitute prompt text, chain derivatives or fall back to text-only. `prepare_referenced_job` prepares input; the provider adapter must enforce reference-capable generation.
5. Review each result against the primary and profile: identical face, hairstyle, age, build, species markings, accessories, style; deliberate clothing changes documented; each scene a genuine, different activity. Regenerate drift from the primary, never from the failed output. Record reference digest, settings and outcome. Nothing is player-visible until approved.
6. If the primary changes, all seven derivative approvals are invalid. Never overwrite approved bytes silently. R2 revision and rating isolation, and PG-only for minors stand.

## Status

Slot registry, schema, preflight and job preparation checks exist (style.json is being aligned to this list). Image generation, approval persistence, provider integration and runtime selection are not built. No image files in Git. Image count follows approved profiles x eight.

## Art style (NPC-17)

Premium Japanese fantasy anime RPG and visual-novel character illustration, one style for every image (`style.json` `styles.default`): crisp clean linework, precisely defined facial features, expressive detailed anime eyes, refined cel shading, clearly defined hair strands, controlled gradients, rich balanced colours, intricate clothing, distinct edges, defined highlights and shadows, believable fabric folds, detailed accessories, cinematic directional lighting, professionally illustrated medieval fantasy environments, consistent stylized anime anatomy for the character's age, species, height and physique. Avoid blurry rendering, painterly softness, excessive haze or bloom, artificial sharpening, photorealism, plastic-looking 3D and unfinished brushwork. Portrait 3:4, preferred 1536 x 2048; professional commercial RPG quality; follow the approved game-wide style references.

### Locked standard (owner reference, 2026-11-25)

| Attribute | Standard |
|---|---|
| Primary style | Premium Japanese fantasy anime |
| Rendering | Sharp, detailed cel shading; crisp precise linework without heavy outlines |
| Detail level | Match the owner-approved reference |
| Colour | Rich and natural; natural bright clean lighting, no excessive bloom |
| Framing | Head to mid-thigh (primary) |
| Aspect / size | 3:4, preferred 1536 x 2048 |
| Background | Detailed occupational or cultural setting |
| Personality | Through posture, facial expression and clothing |
| Never | Photorealism, painterly softness, character blur |

Replicate the artistic technique, not the reference character: men, women, elders, dwarves, elves, monsters and every species keep their own individuality while looking drawn by the same artist. The reference image is held outside git.

## Anatomy checklist (NPC-24, mandatory before any image approval)

Image generation is paused (NPC-24). When it resumes, a reviewer approves an image only after checking: number and handedness of hands, fingers, arms, legs and eyes; no merged, duplicated or missing limbs; hands holding objects correctly; accessories and markings on the same side as the profile and primary; no garbled or modern lettering. Prefer poses with clearly readable hands (at the sides, folded, both hands on a tool) over complex hand-to-face poses.

