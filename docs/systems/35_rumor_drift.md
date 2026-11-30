# 35 Rumours That Drift (DS-10)

Phase 35 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `world.py` (`teller`, `drift_chance`, `drifted`, `spread`), `consequence.py` (credibility in reputation; talk labelled), `codex.py` (labels), `turn.py` (claim `parts`) · Rules: `rules/rumor.json` · Tests: `test_p35_rumor_drift.py` (5)

## 1. Executive assessment

Phase 19 carried talk faithfully from town to town. Real talk changes in the telling: a shove becomes a knifing, the market becomes the docks, and the further a story travels the less anyone should trust it. This phase makes retelling lossy in a way that is deterministic, explained and attributable:
- Each hop lowers credibility.
- A retelling can drift into a distorted version, which is a separate claim, marked false and derived from the original.
- Whether it drifts depends on who in that town repeats it.

The truth is never overwritten: the original claim stays true, and the distorted one is canon as *talk*, not as fact.

## 2. Ideal player experience

You struck a man in the city market. In the city they say exactly that. Two roads away, a gossipy innkeeper's version has you drawing a blade on him at the docks, and the people there are warier of you than the city folk who saw it. The Codex and `/standing` show what is said as unconfirmed talk; they never claim it is true.

## 3. Mechanics

| Element | Rule |
| --- | --- |
| Teller | The most sociable person living in the receiving settlement (deterministic); none in an unpeopled place |
| Drift chance | `0.15 + 0.10 × (hops − 1)`, plus 0.06 × sociability, −0.08 × honesty and −0.03 × caution of the teller, capped at 0.75; never at the source (hop 0) |
| Distorted claim | A rule template per deed (for example damage becomes "beat half to death" or "drew a blade"), filled from the claim's structured `parts`; with 35% chance the place moves to another site in the receiving town. `truth: false`, `derived_from` the original, `credibility` lowered, `origin` the receiving town, so it travels on from there and can drift again |
| Replacement | That town hears only the distorted version; it is never re-drifted for the same town on later turns |
| Credibility in decisions | Hearsay weight × claim credibility × 0.8^hops (phase 22 reputation) |
| Presentation | All heard talk is labelled "(unconfirmed)" in `/standing` and Codex place and faction entries; beliefs from rumour already say "heard as talk, unconfirmed" |

## 4. Decisions

1. **Distortion is a new claim, not an edit.** The original stays canonical truth; the distorted version is a separate, attributable piece of talk. Causality can show where a lie came from (`derived_from`).
2. **Templates, not model rewrites.** A model could make richer distortions, but its text would become canon talk that code cannot check. Per-deed templates fill structured parts only, at no token cost.
3. **Personality matters.** Gossips spread distorted versions more; honest and cautious people repeat what they heard.
4. **No way to know it is distorted from inside the talk.** Like real gossip, the player discovers distortion by comparing versions or going to the source; the Codex never shows the truth flag.

## 9. Integration

Phase 19 spread (roads, dwell, hops), phase 13 personality traits, phase 22 reputation, phase 31 Codex, phase 34 mystery talk (announcements can drift too), phase 11 causality (`derived_from`).

## 15. Testing

- The drift chance grows with distance and gossip and falls with honesty.
- With drift forced, a retelling one road away becomes a derived false claim with lower credibility that replaces the original in that town; the projector accepts the batch; it is never re-drifted.
- Drift is deterministic and never happens at the source.
- Retold talk weighs less in reputation.
- Talk is labelled unconfirmed.

## 16-20. Risks, status

Templates can feel repetitive across long campaigns; the rules list is meant to grow, and the variety screen (phase 5) sees narrated uses. Only deed-bearing talk drifts; news without structured parts travels intact. Implemented and tested offline. Adopt.

## Causal S1 (2026-11-20)
A story moves only by mouth. Talk of a deed fills a town after a living holder there chooses to repeat it (`world.tell_chance`: traits; a victim weighs fear, fondness and resentment toward the doer), and leaves a town only if one of its living people passes it on (`world.relays`). A claim nobody holds never spreads; a town with nobody in it passes nothing on. Drift applies to each retelling as before. Tunables: rules/rumor.json `retell`.

## S1 fixes and S2 (2026-11-20)
Talk is placed from history, so it does not depend on how the player splits their time: a holder tells where they learned it, if alive when they would tell; a victim weighs the bond as it stood when they learned it; a town passes it on if someone living there when it arrived is willing. Talk of a deed, like old news, stops travelling after `news_talk_days` (60). An event and its attribution travel as separate stories.
