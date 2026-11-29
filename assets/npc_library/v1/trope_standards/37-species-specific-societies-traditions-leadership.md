# Section 37 — Species-specific societies, traditions and leadership

Owner-directed generation standards for all 72 existing roles. Read AUTHORING.md, character schema and rules/species.json. Repository baseline 1456; revised 694 people coverage slots. Preserve exact IDs, units and prerequisites. Targets are not population caps or mandatory net-new identities.

## General standards

- Canonical species rules are authoritative for anatomy, naming, age, lifespan, habitat, population rarity, history, institutions, features and burdens. Role names are not species IDs: Dragonkin uses drakekin; Fairy uses fae with compatible phenotype; Elven roles use appropriate high_elf, wood_elf or dark_elf, not a generic elf. Hobgoblin and dryad are pack-only with existing feature prerequisites; do not instantiate without enabled pack and its species rules. All templates adults: actual age >= max(18, species adult_at), apparent age >=20; apparent ranges below are human-equivalent visual targets, never literal chronological ages. Adapt upper apparent ranges to canonical maturation, especially short-lived peoples. Ageless: only under the single rule in AUTHORING.md (explicit age classification). Ratings follow AUTHORING.md; no childlike adult designs.
- Respect actual local demographics and canonical population limits. Rare species reserves are alternative templates distributed across appropriate settlements, not mandatory simultaneous population or human-town quotas. Vampire coven size and one-coven-per-city limit, fae envoy size, merfolk habitat, drakekin landlessness and other restrictions remain binding. Existing compatible occupational and household identities can satisfy overlays. Species-specific roles use named species, not unrelated substitutions. All beastkin use actual canonical kindred. No inherent moral alignment, automatic hostility, universal personality, invented magic, rank or authority; engine adjudicates actual behavior and consequences. Distinguish canonical prejudices and history from character beliefs and current world events.
- Original names and culturally appropriate medieval fantasy clothing, independent motivations and actual livelihood. Every semicolon-separated motif receives distinct coverage; reserves vary independently. Species/body constraints override generic appearance preferences. Specific adult demographic targets apply across cohorts. General roles balanced where compatible; gendered titles preserve role meaning. No unsupported schema fields. Cross-reference leadership, military, adventurers, commerce, crafts, medicine, information, politics, households (33), ordinary residents (34), minors (35), wilderness (36) and intelligent monsters (38). No duplicate identities or invented relationships, settlements, treaties, rank, resources or events.

## Elven societies

Respect the three distinct societies: high elf ranked houses and Speaker, wood elf kin-bands and wardens, dark elf contract-bound houses. Sundering and War of Leaf and Ash shape history; no universal reconciliation or hostility beyond engine rules. Naming follows house, band/tree or contract conventions.

| Exact role / ID | Baseline (repository) | Revised | Apparent age | Canonical species | Required distinct motifs | Specific standard |
|---|---:|---:|---|---|---|---|
| Elven Village Elder — `s37-elven-village-elder` | 18 | 8 | 45–80 adults | wood_elf; high_elf; dark_elf | woodland kin-band elder; dignified high elf elder; dark elf house elder; experienced female mediator; stern traditionalist; reform-minded elder; oral historian; quiet community elder | Actual elder appointment and local community; distinguish village from court or house. |
| Elven Councilor — `s37-elven-councilor` | 18 | 8 | 35–75 adults | high_elf; wood_elf; dark_elf | high elf charter councilor; wood elf band representative; dark elf contract councilor; elegant female councilor; conservative house delegate; reform advocate; scholarly adviser; pragmatic negotiator | Actual council membership, jurisdiction and precedent. |
| Elven Forest Guardian — `s37-elven-forest-guardian` | 24 | 16 | 20–55 adults | wood_elf; high_elf; dark_elf | beautiful adult wood elf archer; stern woodland warden; graceful female scout; veteran cave-mouth guard; patient patrol leader; traditional forest defender; pragmatic tracker; quiet boundary watcher | Two variants per motif; at least eight women, six attractive adult women apparent 20–35. Wood elf majority; others require credible forest affiliation; actual patrol duties. |
| Elven Diplomat — `s37-elven-diplomat` | 18 | 10 | 25–65 adults | high_elf; wood_elf; dark_elf | elegant female court envoy; formal high elf diplomat; woodland trade envoy; dark elf contract negotiator; scholarly treaty specialist; experienced female mediator; pragmatic border envoy; reform-minded diplomat | Two reserves; at least five women, three attractive adult women apparent 25–40; actual delegation. |
| Elven Cultural Historian — `s37-elven-cultural-historian` | 16 | 8 | 35–80 adults | high_elf; wood_elf; dark_elf | charter archivist; forest oral historian; contract historian; female manuscript scholar; Sundering researcher; war memorial historian; genealogist; skeptical historian | Actual sources and divergent cultural accounts; distinguish claims from facts. |
| Elven Craft Master — `s37-elven-craft-master` | 20 | 10 | 25–70 adults | high_elf; wood_elf; dark_elf | refined swordsmith; elegant jeweler; woodland bowyer; woodcarver; dark elf precision artisan; textile master; female enchanting artisan where supported; manuscript craft master | Two reserves; at least four women; actual mastery and materials, no automatic enchantment. |

## Dwarven societies

Karn holds, thanes, clans, guilds and the Ledger of Grudges; parent-name and clan convention. Treaty of Cold Forge and Cog Exile matter; lawful guild status and authority must be established.

| Exact role / ID | Baseline (repository) | Revised | Apparent age | Canonical species | Required distinct motifs | Specific standard |
|---|---:|---:|---|---|---|---|
| Dwarven Clan Chief — `s37-dwarven-clan-chief` | 18 | 8 | 35–75 adults | dwarf | stern thane; practical clan chief; respected female thane; traditionalist chief; reform-minded chief; mountain hold leader; trade-focused chief; defensive clan leader | Actual clan and thane authority. |
| Dwarven Clan Matriarch — `s37-dwarven-clan-matriarch` | 18 | 8 | 35–75 adults | dwarf | formidable matriarch; warm household elder; stern guild-family matriarch; prosperous merchant matriarch; practical mediator; traditional clan historian; independent matriarch; reform-minded matriarch | Women only; actual clan responsibilities, no automatic thane title. |
| Dwarven Clan Elder — `s37-dwarven-clan-elder` | 20 | 8 | 45–80 adults | dwarf | gruff elder smith; grandmotherly elder; grudge-ledger keeper; retired miner; veteran elder; oral historian; experienced female artisan; quiet clan adviser | Balanced genders; actual age and historical knowledge. |
| Dwarven Clan Heir — `s37-dwarven-clan-heir` | 18 | 8 | 20–40 adults | dwarf | earnest male heir; capable female heir; ambitious artisan heir; reluctant heir; scholarly heir; trade-oriented heir; traditional heir; independent heir | Four women and four men; adult only; actual succession status, no guaranteed inheritance. |
| Dwarven Master Artisan — `s37-dwarven-master-artisan` | 24 | 16 | 25–70 adults | dwarf | master blacksmith; master armorer; master stoneworker; master jeweler; master toolmaker; master brewer; master carpenter; accomplished female metalworker | Two variants per motif; at least four women; supported qualifications and guild status. |
| Dwarven Trade Envoy — `s37-dwarven-trade-envoy` | 18 | 8 | 25–65 adults | dwarf | stern trade envoy; accomplished female negotiator; guild representative; ore trade envoy; caravan envoy; contract specialist; cautious border trader; reform-minded envoy | Actual delegation and trade goods. |

## Orc societies

Gharzad steppe clans, chosen leaders and mother-councils; strength owed to vulnerable kin. Ash March and border tensions are history, not inherent aggression. Earned deed-names require actual deeds.

| Exact role / ID | Baseline (repository) | Revised | Apparent age | Canonical species | Required distinct motifs | Specific standard |
|---|---:|---:|---|---|---|---|
| Orc Clan Chief — `s37-orc-clan-chief` | 18 | 8 | 28–55 adults | orc | respected war-veteran chief; pragmatic peaceful chief; female clan chief; protective chief; trade-oriented chief; stern traditionalist; reform-minded chief; reluctant chief | Actual clan support and mother-council limits; no automatic war. |
| Orc Clan Matriarch — `s37-orc-clan-matriarch` | 18 | 8 | 30–55 adults | orc | formidable mother-council member; nurturing matriarch; stern mediator; elder strategist; pastoral matriarch; trade matriarch; reform-minded matriarch; respected community protector | Women only; actual mother-council or household standing. |
| Orc Elder — `s37-orc-elder` | 20 | 8 | 45–60 adults | orc | elder storyteller; grandmotherly elder; retired herder; veteran elder; clan memory keeper; practical female mediator; elder artisan; quiet adviser | Actual lifespan within canon; avoid human elderly age defaults. |
| Orc Diplomat — `s37-orc-diplomat` | 18 | 8 | 25–50 adults | orc | honor-minded envoy; female peace negotiator; trade diplomat; border mediator; clan representative; multilingual envoy; pragmatic treaty specialist; traditionalist diplomat | Actual delegation; no automatic intimidation or treaty. |
| Orc Scholar — `s37-orc-scholar` | 16 | 8 | 22–50 adults | orc | oral historian; legal scholar; agricultural researcher; female language scholar; military history scholar; medicine researcher; astronomy enthusiast; independent teacher | Actual education; scholarly competence not treated as impossible. |
| Orc Healer — `s37-orc-healer` | 20 | 10 | 22–55 adults | orc | experienced clan healer; female herbalist; field medic; pastoral remedy specialist; midwife; practical male healer; community health worker; traveling healer | Two reserves; supported medicine only, no inherent shamanic magic. |

## Beastkin societies

Kindreds and Hall-moot after Collarbreak; actual kindred required. Wolf, cat, fox and hare are canonical kindreds; verify others before use. Naming uses given name and kindred, not imposed collar-names. Leash Laws affect regional politics without defining every biography.

| Exact role / ID | Baseline (repository) | Revised | Apparent age | Canonical species | Required distinct motifs | Specific standard |
|---|---:|---:|---|---|---|---|
| Beastkin Village Chief — `s37-beastkin-village-chief` | 22 | 12 | 28–60 adults | beastkin | wolf-kindred chief; cat-kindred chief; fox-kindred chief; hare-kindred chief; respected female leader; trade-oriented leader; practical mediator; reform-minded village head | Four reserves; represent all four canonical kindreds; actual leadership. |
| Beastkin Clan Elder — `s37-beastkin-clan-elder` | 24 | 12 | 45–65 adults | beastkin | wolf elder; cat elder; fox elder; hare elder; grandmotherly elder; veteran elder; oral historian; community mediator | Four reserves; balanced genders, all four kindreds. |
| Beastkin Clan Representative — `s37-beastkin-clan-representative` | 22 | 12 | 25–60 adults | beastkin | wolf Hall-moot delegate; cat delegate; fox delegate; hare delegate; female negotiator; labor-rights representative; trade delegate; community mediator | Four reserves; actual mandate and Hall-moot affiliation where applicable. |
| Beastkin Tribal Historian — `s37-beastkin-tribal-historian` | 16 | 8 | 30–65 adults | beastkin | wolf oral historian; cat genealogist; fox records scholar; hare tradition keeper; Collarbreak researcher; female community historian; regional historian; skeptical archivist | Actual sources and community history; no universal personal trauma. |
| Beastkin Merchant — `s37-beastkin-merchant` | 28 | 16 | 20–60 adults | beastkin | fox traveling merchant; cat shopkeeper; wolf caravan supplier; hare provisions trader; attractive adult female merchant; experienced female proprietor; practical wholesaler; cautious independent trader | Two variants per motif; all four kindreds; actual stock and routes. |
| Beastkin Artisan — `s37-beastkin-artisan` | 28 | 16 | 20–60 adults | beastkin | wolf leatherworker; cat tailor; fox jeweler; hare baker; female craft master; practical carpenter; metalworker; textile artisan | Two variants per motif; all four kindreds, actual training. |
| Beastkin Ranger — `s37-beastkin-ranger` | 26 | 16 | 20–55 adults | beastkin | wolf tracker; fox scout; cat woodland ranger; hare field ranger; beautiful adult female ranger; veteran patrol specialist; cautious guide; independent wilderness ranger | Two variants per motif; eight women including six attractive adults apparent 20–35; all four kindreds; supported senses only. |

## Goblin societies

Warrens, bosses accountable for provisions, shared resources and the Warren Clearances. Short names plus warren; no default enemy classification, theft or incompetence. Actual age and apparent age both adult.

| Exact role / ID | Baseline (repository) | Revised | Apparent age | Canonical species | Required distinct motifs | Specific standard |
|---|---:|---:|---|---|---|---|
| Goblin Settlement Leader — `s37-goblin-settlement-leader` | 20 | 8 | 25–45 adults | goblin | resourceful warren boss; pragmatic female leader; food-supply organizer; cautious negotiator; elected community leader; traditional boss; reform-minded leader; independent settlement founder | Actual warren support and resources. |
| Goblin Engineer — `s37-goblin-engineer` | 24 | 12 | 20–45 adults | goblin | salvage engineer; mechanical repair specialist; female inventor; waterworks engineer; tool designer; structural repair specialist; workshop technician; practical device builder | Four reserves; actual skills, tools and supported technology; no automatic explosives expertise. |
| Goblin Merchant — `s37-goblin-merchant` | 24 | 12 | 20–45 adults | goblin | scrap trader; female shopkeeper; warren provisions trader; traveling merchant; secondhand tool dealer; market vendor; honest wholesaler; resourceful barter specialist | Four reserves; actual stock, permissions and prices; no automatic stolen goods. |
| Goblin Scholar — `s37-goblin-scholar` | 18 | 8 | 20–45 adults | goblin | warren historian; practical scholar; female mathematician; oral tradition scholar; material researcher; language student; legal scholar; independent educator | Actual education and sources. |
| Goblin Diplomat — `s37-goblin-diplomat` | 16 | 6 | 22–45 adults | goblin | warren envoy; female negotiator; trade representative; land-rights advocate; cautious mediator; multilingual diplomat | Actual mandate; no automatic deception. |

## Hobgoblin societies

Feature-gated pack species; preserve species:hobgoblin prerequisite. No canonical core anatomy, lifespan, government or inherent traits may be invented; enabled pack must supply them.

| Exact role / ID | Baseline (repository) | Revised | Apparent age | Canonical species | Required distinct motifs | Specific standard |
|---|---:|---:|---|---|---|---|
| Hobgoblin Military Officer — `s37-hobgoblin-military-officer` | 18 | 8 | 20–65 adults | pack:hobgoblin | disciplined officer; veteran commander; female officer; logistics officer; patrol officer; training officer; cautious strategist; reform-minded officer | Conditional only; pack age and military rank rules govern; actual commission. |
| Hobgoblin Civic Administrator — `s37-hobgoblin-civic-administrator` | 16 | 6 | 20–65 adults | pack:hobgoblin | records administrator; female civic official; resource planner; settlement clerk; infrastructure coordinator; legal administrator | Conditional only; actual pack institutions and appointment. |

## Giantkin societies

Northern hill steads, elders and contests; feat-names earned, not fabricated. Felling of the High Steads and scarce settlements; scale equipment and buildings to actual anatomy.

| Exact role / ID | Baseline (repository) | Revised | Apparent age | Canonical species | Required distinct motifs | Specific standard |
|---|---:|---:|---|---|---|---|
| Giantkin Clan Leader — `s37-giantkin-clan-leader` | 18 | 8 | 35–80 adults | giantkin | respected stead elder; formidable female leader; contest mediator; veteran community leader; pastoral chief; practical organizer; traditionalist; reform-minded leader | Actual stead and dispute authority. |
| Giantkin Artisan — `s37-giantkin-artisan` | 22 | 10 | 25–75 adults | giantkin | large-scale stoneworker; carpenter; female artisan; toolmaker; textile worker; bridge builder; sculptor; practical repair specialist | Two reserves; actual scale, tools and craft competence. |
| Giantkin Adventurer — `s37-giantkin-adventurer` | 26 | 12 | 20–65 adults | giantkin | shield bearer; heavy weapon specialist; explorer; female warrior; support adventurer; veteran traveler; scout adapted to terrain; practical party member | Four reserves; at least four women; supported rank and gear, no automatic giant strength beyond rules. |
| Giantkin Farmer — `s37-giantkin-farmer` | 18 | 8 | 25–75 adults | giantkin | hill farmer; female smallholder; livestock keeper; terrace farmer; grain grower; pastoral settler; independent farmer; community farm organizer | Actual land, tools, seasons and yields. |

## Gnome societies

Workshop-families, tinker-towns, Cog Exile, workshop surnames and nicknames. Inventions must fit canonical technology and crafting; no automatic modern machinery.

| Exact role / ID | Baseline (repository) | Revised | Apparent age | Canonical species | Required distinct motifs | Specific standard |
|---|---:|---:|---|---|---|---|
| Gnome Inventor — `s37-gnome-inventor` | 26 | 16 | 20–70 adults | gnome | eccentric inventor; practical female inventor; clockwork specialist; measuring-instrument maker; mechanical repair inventor; enthusiastic tinkerer; cautious experimentalist; workshop innovator | Two variants per motif; at least six women; actual designs, materials, limitations. |
| Gnome Elder — `s37-gnome-elder` | 16 | 8 | 45–80 adults | gnome | elder inventor; grandmotherly workshop elder; retired engineer; Cog Exile historian; practical mentor; stern workshop adviser; eccentric elder; community mediator | Balanced genders; actual age and authority. |
| Gnome Merchant — `s37-gnome-merchant` | 20 | 10 | 20–65 adults | gnome | device merchant; female tool trader; workshop supplier; precision instrument dealer; traveling tinkerer; book trader; cautious merchant; practical material supplier | Two reserves; actual stock and trade rights. |

## Halfling societies

River vales, household moots, hospitality law and household/vale names. Hospitality does not imply unlimited supplies or automatic friendship.

| Exact role / ID | Baseline (repository) | Revised | Apparent age | Canonical species | Required distinct motifs | Specific standard |
|---|---:|---:|---|---|---|---|
| Halfling Village Elder — `s37-halfling-village-elder` | 18 | 8 | 45–80 adults | halfling | warm grandmotherly elder; jovial grandfather; stern household delegate; retired farmer; community mediator; river tradition keeper; practical female elder; quiet adviser | Balanced genders; actual moot standing. |
| Halfling Farmer — `s37-halfling-farmer` | 24 | 12 | 20–70 adults | halfling | grain farmer; vegetable grower; female smallholder; river meadow farmer; orchard keeper; livestock farmer; family farmer; independent grower | Four reserves; actual land and production. |
| Halfling Artisan — `s37-halfling-artisan` | 20 | 10 | 20–65 adults | halfling | baker; brewer; tailor; woodworker; female artisan; basket maker; potter; riverboat repair artisan | Two reserves; actual craft and resources. |

## Lizardfolk societies

Clutch-clans, speakers and memory-keepers; clutch and earned deed names. Sedge marshes and Draining of the Sedge. Communal property and expressions of emotion through action; no assumption of cruelty.

| Exact role / ID | Baseline (repository) | Revised | Apparent age | Canonical species | Required distinct motifs | Specific standard |
|---|---:|---:|---|---|---|---|
| Lizardfolk Clan Chief — `s37-lizardfolk-clan-chief` | 18 | 8 | 28–70 adults | lizardfolk | clutch speaker; female clan leader; marsh elder; practical mediator; traditionalist; reform-minded speaker; border negotiator; community resource leader | Actual clutch mandate and habitat. |
| Lizardfolk Scholar — `s37-lizardfolk-scholar` | 16 | 8 | 20–65 adults | lizardfolk | memory-keeper; marsh ecology scholar; female historian; waterway scholar; language interpreter; clutch genealogist; practical researcher; legal tradition scholar | Actual sources and education. |
| Lizardfolk Merchant — `s37-lizardfolk-merchant` | 22 | 10 | 20–65 adults | lizardfolk | river trader; female merchant; fishery supplier; reed craft trader; marsh remedy trader; barter specialist; cautious border merchant; traveling waterway supplier | Two reserves; actual routes and climate limitations. |
| Lizardfolk Ranger — `s37-lizardfolk-ranger` | 24 | 12 | 20–60 adults | lizardfolk | marsh tracker; river patrol ranger; female scout; wetland guide; border ranger; cautious nature observer; veteran waterway defender; independent ranger | Four reserves; supported senses and environment, no automatic aquatic powers. |

## Dragonkin societies

Canonical species ID is drakekin, not dragonkin. Oathfire lineages, Keepers of Oaths, fire-books and the fallen empire. Lineage and legion names require supported affiliation; no dragon transformation or flight unless explicitly supported.

| Exact role / ID | Baseline (repository) | Revised | Apparent age | Canonical species | Required distinct motifs | Specific standard |
|---|---:|---:|---|---|---|---|
| Dragonkin Clan Elder — `s37-dragonkin-clan-elder` | 18 | 8 | 45–80 adults | drakekin | Keeper of Oaths; dignified lineage elder; female oath keeper; retired legion veteran; fire-book custodian; displaced lineage elder; traditionalist; reform-minded adviser | Actual lineage standing and oath records. |
| Dragonkin Warrior — `s37-dragonkin-warrior` | 24 | 12 | 20–65 adults | drakekin | sworn warrior; disciplined veteran; female warrior; oath-bound guard; former legion-style soldier; border defender; independent adventurer; protective company member | Four reserves; at least four women; actual oath, rank and supported abilities. |
| Dragonkin Diplomat — `s37-dragonkin-diplomat` | 18 | 8 | 25–70 adults | drakekin | formal lineage envoy; female negotiator; oath witness; former imperial tradition scholar; border envoy; trade diplomat; pragmatic mediator; independent representative | Actual mandate and witnessed agreements. |
| Dragonkin Merchant — `s37-dragonkin-merchant` | 18 | 8 | 20–65 adults | drakekin | lineage merchant; female trader; southern caravan supplier; equipment merchant; ruin-city trader; contract-conscious merchant; independent shopkeeper; displaced merchant | Actual stock, route and oath obligations. |

## Merfolk societies

Coastal shoals, tide-mothers, sung law and shortened song-names; Net Wars and buoy boundaries. Keep-wet requirement and aquatic habitat apply; no automatic land mobility.

| Exact role / ID | Baseline (repository) | Revised | Apparent age | Canonical species | Required distinct motifs | Specific standard |
|---|---:|---:|---|---|---|---|
| Merfolk City Leader — `s37-merfolk-city-leader` | 18 | 8 | 35–75 adults | merfolk | tide-mother; experienced female shoal leader; song-law custodian; trade-oriented leader; traditionalist leader; reef steward; pragmatic mediator; reform-minded community leader | At least six women; tide-mother role female; other leaders only if canonically appointed. |
| Merfolk Diplomat — `s37-merfolk-diplomat` | 16 | 8 | 25–65 adults | merfolk | elegant adult female envoy; song-law negotiator; coastal trade diplomat; male shoal representative; net-wars mediator; multilingual envoy; boundary negotiator; cautious treaty specialist | At least four women; actual delegation and water access. |
| Merfolk Healer — `s37-merfolk-healer` | 18 | 8 | 24–70 adults | merfolk | beautiful adult reef healer; experienced tide healer; sea herb specialist; practical male healer; female community medic; aquatic remedy researcher; elder caregiver; cautious traveling healer | At least six women, four attractive adults apparent 24–40; actual remedies, no automatic magic. |
| Merfolk Merchant — `s37-merfolk-merchant` | 20 | 10 | 20–65 adults | merfolk | pearl trader; female coastal merchant; seaweed supplier; shell artisan trader; reef provisions merchant; song-debt trader; cautious port contact; independent shoal merchant | Two reserves; actual goods and coastal access. |

## Fairy societies

Fairy roles use canonical fae only where phenotype fits. Courts of Bloom and Frost, Bargain Laws, witnessed bargains, use-names and guarded true names. Very rare in human settlements. Adults must plainly look adult; no childlike fairy design for adult profiles.

| Exact role / ID | Baseline (repository) | Revised | Apparent age | Canonical species | Required distinct motifs | Specific standard |
|---|---:|---:|---|---|---|---|
| Fairy Court Representative — `s37-fairy-court-representative` | 18 | 6 | 25–65 adults | fae | Bloom court envoy; Frost court envoy; elegant adult female representative; formal male envoy; witnessed bargain specialist; cautious court intermediary | Actual court mandate and witnessed treaty conditions. |
| Fairy Artisan — `s37-fairy-artisan` | 20 | 8 | 20–65 adults | fae | Bloom court artisan; Frost court artisan; adult textile artisan; jewelry maker; floral craft specialist; female craft master; miniature object specialist; independent artisan | Actual materials and supported craft; adult anatomy and apparent age. |
| Fairy Merchant — `s37-fairy-merchant` | 18 | 6 | 20–65 adults | fae | court trader; female bargain merchant; seasonal goods dealer; witnessed exchange specialist; independent woodland trader; cautious mortal-market envoy | Actual bargain terms, witnesses and stock. |

## Dryad societies

Feature-gated pack species; preserve species:dryad. Grove bonds, anatomy, age, magic and habitat only from enabled pack; no inferred powers or core fae substitution.

| Exact role / ID | Baseline (repository) | Revised | Apparent age | Canonical species | Required distinct motifs | Specific standard |
|---|---:|---:|---|---|---|---|
| Dryad Grove Guardian — `s37-dryad-grove-guardian` | 20 | 8 | 20–65 adults | pack:dryad | adult grove sentinel; experienced grove guardian; female protector; male protector where supported; cautious boundary keeper; community guardian; traditional custodian; practical habitat steward | Conditional only; actual grove and pack-supported duties; gender motifs adapt to pack. |
| Dryad Elder — `s37-dryad-elder` | 16 | 6 | 40–80 adults | pack:dryad | respected grove elder; elder tradition keeper; community mediator; historical witness; experienced custodian; reform-minded elder | Conditional only; actual pack lifespan and authority. |

## Demonkin societies

Scattered houses and chosen families, Brand Edicts, local public names and private house names. No automatic demon allegiance, evil, infernal magic or visible registration; local laws determine circumstances.

| Exact role / ID | Baseline (repository) | Revised | Apparent age | Canonical species | Required distinct motifs | Specific standard |
|---|---:|---:|---|---|---|---|
| Demonkin Civilian — `s37-demonkin-civilian` | 30 | 16 | 20–75 adults | demonkin | ordinary wage earner; cheerful female civilian; independent male civilian; family-oriented resident; artisan relative; scholarly resident; private house member; prosperous ordinary resident | Two variants per motif; balanced genders, diverse appearances, no universal persecution plot. |
| Demonkin Merchant — `s37-demonkin-merchant` | 20 | 10 | 20–65 adults | demonkin | independent female merchant; cautious shopkeeper; house trader; traveling supplier; honest market vendor; prosperous proprietor; discreet merchant; practical caravan contact | Two reserves; actual stock and regional registration law. |
| Demonkin Noble — `s37-demonkin-noble` | 18 | 8 | 25–70 adults | demonkin | elegant adult noblewoman; distinguished nobleman; house representative; discreet aristocrat; reform-minded noble; traditional noble; independent estate holder; diplomatic noble | Four women and four men; actual title, estate and jurisdiction. |
| Demonkin Adventurer — `s37-demonkin-adventurer` | 24 | 12 | 20–60 adults | demonkin | female swordswoman; male fighter; supported mage; scout; healer where trained; independent explorer; shield bearer; support adventurer | Four reserves; balanced genders, at least four attractive adult women apparent 20–35; actual rank and abilities. |

## Vampire societies

Very rare covens of 3–9, at most one per city; Quiet Law, willing or paid feeding, no killing or unauthorized turning, sunrise burden, Lantern Purge. Public identity and private lineage separated; no automatic predation, immortality or authority.

| Exact role / ID | Baseline (repository) | Revised | Apparent age | Canonical species | Required distinct motifs | Specific standard |
|---|---:|---:|---|---|---|---|
| Vampire Noble — `s37-vampire-noble` | 18 | 6 | 25–70 adults | vampire | elegant adult noblewoman; distinguished nobleman; discreet lineage aristocrat; licensed noble where supported; reserved estate holder; former noble retaining social manners | Three women and three men; actual noble status, legal circumstances, age and coven placement. |
| Vampire Merchant — `s37-vampire-merchant` | 16 | 6 | 20–65 adults | vampire | night merchant; female proprietor; licensed trader where supported; discreet antiques dealer; nocturnal supplier; independent merchant | Actual nocturnal logistics, stock and legality. |
| Vampire Scholar — `s37-vampire-scholar` | 18 | 6 | 25–75 adults | vampire | historical witness; female manuscript scholar; lineage archivist; legal researcher; nocturnal researcher; cautious independent scholar | Actual lived chronology and records, no omniscience. |

## Multicultural societies

Use actual regional demographics, reciprocal household links, canonical biological compatibility, adoption and chosen family. Distinguish cultural interpretation from language skill and diplomatic authority. No universal harmony or hostility.

| Exact role / ID | Baseline (repository) | Revised | Apparent age | Canonical species | Required distinct motifs | Specific standard |
|---|---:|---:|---|---|---|---|
| Mixed-Species Household Member — `s37-mixed-species-household-member` | 36 | 16 | 20–75 adults | human; half_elf; half_orc; dwarf; halfling; beastkin; high_elf; orc; gnome; demonkin | adult mixed-species spouse; adult adopted relative; adult sibling in blended family; adult chosen-family member; adult multicultural household head; adult in-law; adult family business partner; adult independent household member | Two variants per motif; actual reciprocal links; no automatic mixed offspring; minors section 35. |
| Multicultural Settlement Leader — `s37-multicultural-settlement-leader` | 22 | 10 | 30–75 adults | human; half_elf; dwarf; halfling; beastkin; orc; gnome; goblin | elected settlement leader; female civic leader; mixed-community elder; trade-centered leader; reform-minded leader; pragmatic mediator; former administrator; community organizer | Two reserves; actual mandate and demographic setting. |
| Interspecies Relations Diplomat — `s37-interspecies-relations-diplomat` | 20 | 10 | 25–70 adults | human; half_elf; half_orc; high_elf; dwarf; beastkin; orc; demonkin | multilingual envoy; female treaty negotiator; border mediator; cultural liaison; trade diplomat; legal specialist; minority community representative; experienced peace envoy | Two reserves; actual mandate, language and treaty constraints. |
| Migrant Community Elder — `s37-migrant-community-elder` | 20 | 8 | 45–80 adults | human; dwarf; halfling; beastkin; orc; goblin; half_elf; demonkin | migrant household elder; female community organizer; oral historian; retired migrant merchant; language mentor; cultural tradition keeper; community mediator; quiet elder | Actual migration history and lifespan; no automatic trauma. |
| Cultural Interpreter — `s37-cultural-interpreter` | 22 | 12 | 20–70 adults | human; half_elf; half_orc; beastkin; dwarf; high_elf; gnome; halfling | market interpreter; court interpreter; female cultural liaison; trade customs specialist; ritual interpreter; migrant community interpreter; multilingual scholar; practical community translator | Four reserves; actual languages and cultural knowledge; no universal translation. |
| Traditional Festival Organizer — `s37-traditional-festival-organizer` | 20 | 12 | 20–75 adults | human; halfling; beastkin; dwarf; wood_elf; orc; gnome; half_elf | harvest festival organizer; clan remembrance organizer; woodland seasonal organizer; river celebration organizer; female community organizer; craft festival coordinator; multicultural event planner; traditional music organizer | Four reserves; actual calendar, traditions, budget and authority. |

## Acceptance gates

Verify all 72 original IDs, exact units and prerequisites, distinct motifs, canonical species mapping, age and appearance, kindreds, population and placement limits, actual naming conventions, supported culture, history, skills, leadership and relationships. Verify pack-only roles remain unavailable without enabled species definitions. Verify no unsupported species traits, fictional institutions outside established lore, automatic world outcomes or duplicated identities. Record qualitative review and motif coverage before export or R2 production. Runtime integration and regression tests remain separate.

Revised total: 694 people coverage slots, not necessarily unique new identities.
