# NPC naming conventions

Binding standard for owner ruling NPC-07 (and the name items of NPC-14). `rules/species.json` is canonical for each people's naming custom; `naming_standards.json` holds the machine-readable inventories and limits; `production_names.py` enforces them. This file is the author guide.

## How to name

1. **Invent, never pick.** Build each name from the species' (and region's) sound inventory in `naming_standards.json`. Examples show the pattern only. Copying an example, or reusing an earlier example, counts toward the discouraged limit (1 use per name).
2. **Choose the culture first.** Use `identity.culture` to choose the region, kindred or court. Names follow the culture the character grew up in, not their looks.
3. **Form the family part from the culture's rule.** Do not give everyone a shared surname: dwarves use patronymics, oni put the clan first, warren and workshop names come from where the character lives or works, and fae have no family name.
4. **Keep public fields public.** `full_name` is the stable public identity. `preferred_name` is the name people use, and it must appear in `full_name` or `aliases`. Ranks go in `titles`. Bynames, deed-names, nicknames, song-names and courtesy names go in `aliases`. True names, pack-names, call-notes and private house names never go in `full_name` or `preferred_name`. A fae's true name and a werewolf's pack-name are never written in any field.
5. **Use plain letters.** Only letters, single spaces and single hyphens are allowed. Apostrophes are never allowed as exotic markers, and numbers are not allowed in names (a legion "Ninth" goes in `titles`).

## Limits (`global.limits`)

| Check | Severity |
|---|---|
| Exact duplicate full name (normalized) | error |
| Given name used more than 3 times library-wide | error |
| Discouraged or example given name used more than once | error |
| Hard-ban famous identity (Gandalf, Drizzt, Geralt, Elara Voss and the like) | error |
| Apostrophe, digit or other invalid character in `full_name` or `preferred_name` | error |
| Secret or true name marker in a public field | error |
| Clan-first species written given-first | error |
| Near-duplicate core name (edit distance 1 when 6 letters or fewer, otherwise 2) | warning |
| Same given name, same preferred name or same 4-letter prefix within a role or site; initial-letter clustering | warning |
| Phonology outside the culture inventory; missing patronymic; honorific or byname inside `full_name` | warning |
| Kin whose names break their culture's family rule | warning |
| Discouraged family name used by more than one household | warning |

**Discouraged names** are LLM favourites, limited rather than banned. The list in `global.discouraged_given` includes Mara, Elowen, Liora, Thalia, Kael, Lyra, Seraphina, Aria, Lucien, Rowan, Elara, Elias, Aldric, Kira, Sera, Corin, Elin, Elaris, Nyx, Zephyr, Cassian, Silas, Isolde, Wren and Ember. The family names in `global.discouraged_family` include Voss, Thorne, Blackwood, Ashford, Nightshade, Ravenwood, Hawthorne and Stormwind. Earlier versions' examples are in `retired_examples`. Run `python3 production_names.py report` to see usage counts and capacity.

## Human (five regions; choose by `identity.culture`)

| Region | Sound | Family part |
|---|---|---|
| river (river kingdoms, free cities) | clipped, plain; 1-2 syllables | trade, place (-ford, -ley, -wick, -stead) or father's given + -s; gentry add "of {seat}" |
| north (fjords, holds) | heavy codas (-ld, -rn, -lf); 1-2 syllables | patronymic from either parent: -sen, -dotter, -barn (neutral); no inherited surname |
| south (sun coast, caravan ports) | open vowels, q/kh/z; 2-3 syllables | a parent's given unchanged as second name; merchants and gentry add an al- nisba |
| west (hill and moor) | soft liquids, gw/ll/dd; 1-3 syllables | steading name in -ach, -og, -an, -ell, shared by the steading |
| east (march towns) | clustered onsets (zd, sv, vl), -a/-ka and -ek/-ir endings | founder or place name + -ar, -ek, -any, shared by the family |

Commoners: given + family. Gentry: given + house + "of {seat}"; titles (Ser, Dame, Lord, Lady, Reeve) only for actual rank. Bynames ("Long Hedda") go in aliases.

## Elves

- **High elf**: flowing l/r/n/s/th/v with paired vowels, no k/z/x, 2-4 syllables. Given + house ("Isvennara of House Lirethal"). A child takes the house of the higher-ranked parent, and adoptees take the house name. Unhoused elves use "of {spire city}". A courtesy name given at the first century goes in aliases.
- **Wood elf**: short woodland cadence, 1-3 syllables. Given + band ("Hethra of the Sallowmere"). A child takes the band they are born into. A dead kinsman's name is not reused until their braid-token is buried.
- **Dark elf**: s/z/v/sh/zh/k, 2-3 syllables, no apostrophes and no "zz". Given + house ("Seshriv Anzhereth"). The birth contract names the child's house. Contract-titles (Second Signatory) go in titles only.

## Other peoples

- **Dwarf**: closed, firm syllables, 1-2 syllables. Given + patronymic or matronymic + "of Clan X" ("Hegga Brodsdottir of Clan Varrund"; her son is "Ulmar Heggason of Clan Varrund"). Form the patronymic from a parent's given name with -son, -dottir or -bern (neutral). Never copy the parent's patronymic. The clan is shared by kin and does not change at marriage.
- **Halfling**: warm, compact, 1-2 syllables; word-names (plants, weather, tools) are fine. Given + household name ("Wenna Coldbarrow"). Fosterlings and spouses who move in take the household name.
- **Orc**: strong stops and z/zh/gh, 1-3 syllables. Given + "of the {Clan}" ("Dushka of the Salt Wells"). Children belong to the mother's clan unless adopted. A deed-name ("called Oxbreaker") is earned, goes in aliases, and needs the deed in the character's history.
- **Beastkin**: names by kindred, never animal puns. Wolf names are sturdy and 2 syllables, cat names light and clipped, fox names brisk and 2-3 syllables, hare names short with soft stops. Given + family name chosen at or after the Collarbreak, plus "of the {Kindred}-kindred" in formal use. A collar-name is never a `full_name`; record it only as an alias, with its history.
- **Drakekin**: resonant k/r/z/th/zh, 2-3 syllables. Given + "of the {X} Line" ("Ozharva of the Glass Line"). The legion number goes in titles. An oathbreaker loses the Line.
- **Demonkin**: a public name in the local (usually human) style ("Hanne Ostler"). The house name (two syllables, v/s/th/z) is used only among their own and goes only in aliases. Slurs are never names.
- **Gnome**: lively, 2-3 syllables. Given + workshop name ("Tozzi Latchmore"). Everyone who works in the workshop, apprentices included, takes the workshop name. The string of earned nicknames goes in aliases.
- **Goblin**: crisp, 1-2 syllables. One name + "of {Warren}" ("Zub of Saltcellar"). The warren name belongs to the site and its residents, not to kin. A local town name for an integrated goblin goes in aliases.
- **Half-elf**: a human given name + an elven house name, or an elven given name + a human family name, depending on who raised them. They take either parent's family name.
- **Half-orc**: a human given name + a family name or nickname, or a shortened orc name + a clan if adopted.
- **Giantkin**: broad vowels (oa, uu), hr- onsets, 1-2 syllables. Given + "of {Stead}" ("Boald of Highcairn"). A feat-name such as "Bridge-lifter" goes in titles, and only if the feat is in the character's history.
- **Lizardfolk**: native names use s/sh/k/t/th and long vowels. The usual `full_name` is a translated clutch-name ("Last-of-the-Silt-Bank"). The deed-name and the native form go in aliases. Clutch-mates share the place part; kinship is not marked in names.
- **Wingfolk**: short calls (k, t, r, ee, ai), 1-2 syllables. Given + "of the {Flight} flight" ("Wikra of the Gannet Ledge flight"). The call-note is used only by kin and is never written in public fields.
- **Merfolk**: open vowels and liquids. The land-name (1-2 syllables) is cut from a long song-name. Land-name + "of the {Shoal}" ("Ylo of the Kelp Narrows"). The song-name may go in aliases.
- **Vampire**: the name from life in their birth culture + "of the {X} Line" ("Gerlinde Haskett of the Vellum Line"). The Line comes from the maker and is shared by covenmates. Mortal kin keep the mortal family name.
- **Werewolf**: an ordinary name from their birth culture. The pack-name is secret and never written.
- **Starborn**: an ordinary birth name in the local style is the `full_name`. The temple-name goes in titles ("Sister Vaelin"). Avoid Aur-, Sol-, Lux- and Cel- clichés.
- **Fae**: a use-name, which is a word of the court's season or a title-name, + "of the {Bloom|Frost} Court" ("Lady Sloe of the Frost Court"). Use-names are individual. The true name is never written anywhere.
- **Oni**: open CV syllables, with n the only coda. The clan name comes first, then the given name ("Tsurumaki Hoku"), and `preferred_name` is the given name. Children carry the clan of the parent whose clan claims them.

Non-core entities follow `noncore_policy`: animals have call-names, sentient items have earned names or maker designations, and none of them gets a forced surname.

## Capacity

`capacity_report(species)` estimates how many distinct usable names each species can support. It uses a packing bound over the inventory, keeps 10% as acceptable to an author, and caps full names by the given-name limit. From the 2026-11-25 inventories, given/full: goblin 830/2,490 (the smallest), wingfolk 1.4k/4.3k, fae 1.5k/4.5k, giantkin 2.0k/5.9k, merfolk 2.2k/6.6k, high elf 2.3k/6.8k, dwarf 5.6k/16.9k, human 56k/169k (the largest own pool). Species that borrow names share their donors' pools. Before a large cohort of one small-pool species, widen that species' inventory.
