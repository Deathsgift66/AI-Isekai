"""Reference packages (NPC-15) and an end-to-end run of the production CLI on a temporary copy of the library.

The six packages under reference/ are fixtures: they are excluded from the production scan, manifest and coverage,
and are validated here in a temporary library (never in the real one). The end-to-end tests run the documented
sequence for package 2 (a married household) and package 6 (a linked pair): approve-world, approve-contract,
reserve, place the profiles, validate --unit, review-character, review-pair, close, coverage-details and stages.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import npc_library as npc

LIB = Path(__file__).resolve().parent
REPO = LIB.parents[2]
REF = LIB / "reference"
PACKAGES = ("p1-guild-receptionist", "p2-married-merchants", "p3-minor-and-guardians", "p4-dwarven-household",
            "p5-inn-cat", "p6-rival-partners")
# Known warnings and why: production_names has no naming row for packs.json kinds, so a library-only animal
# ('kind:cat', call-name only per noncore_policy) is flagged for review. It is a warning, not an error.
KNOWN_WARNINGS = set()
KNOWN_AUDIT_ERRORS = set()


def temp_library(test):
    """A throwaway repository with a copy of the library (no characters, reviews, ledger or contract approvals)
    and links to the repository's rules and runtime. Returns (repo root, library root)."""
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    lib = root / "assets" / "npc_library" / "v1"
    shutil.copytree(LIB, lib, ignore=shutil.ignore_patterns("NPC", "characters", "households", "reviews", "roster",
                                                            "executable", "reference", "__pycache__"))
    (root / "rules").symlink_to(REPO / "rules")
    (root / "runtime").symlink_to(REPO / "runtime")
    unscope(lib)
    return root, lib


def unscope(lib):
    """The packages exercise the full-scale pipeline, so the copy drops the launch tier (NPC-32): launch_qty defaults
    to qty and the launch target line says so (test_production_launch covers the launch tier)."""
    import production_launch as launch
    path = lib / "role_catalog.json"
    cat = json.loads(path.read_text(encoding="utf-8"))
    cat.pop("launch", None)
    for s in cat["sections"]:
        s["roles"] = [{k: v for k, v in r.items() if k not in ("launch_qty", "launch", "launch_motifs")} for r in s["roles"]]
    path.write_text(json.dumps(cat, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    doc = lib / "AUTHORING.md"
    doc.write_text(launch.rewrite_marker(doc.read_text(encoding="utf-8"), cat), encoding="utf-8")
    (lib / "contracts" / "launch" / "approvals.json").unlink(missing_ok=True)
    cov_path = lib / "coverage.json"                 # the copied index, at full scale (read by the master audit)
    cov = json.loads(cov_path.read_text(encoding="utf-8"))
    cov["slots"] = cov["expansion"]["slots"]
    for s in cov["sections"]:
        s["launch_qty"] = s["expansion_qty"]
        for r in s["roles"]:
            r["launch_qty"] = r["expansion_qty"]
    cov_path.write_text(json.dumps(cov, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def place(lib, package):
    """Copy a package's profiles and household files into the library."""
    for sub in ("NPC", "households"):
        if (REF / package / sub).exists():
            shutil.copytree(REF / package / sub, lib / sub, dirs_exist_ok=True)


def profiles(package):
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted((REF / package / "NPC").rglob("*.json"))}


def body(path, out):
    """A fixture review body without its '_example' marker (the tool would keep extra keys in the record)."""
    data = {k: v for k, v in json.loads(path.read_text(encoding="utf-8")).items() if k != "_example"}
    out.write_text(json.dumps(data), encoding="utf-8")
    return out


class Cli:
    def __init__(self, root, lib):
        self.root, self.lib = root, lib

    def __call__(self, *args, ok=True):
        r = subprocess.run([sys.executable, str(self.lib / "npc_library.py"), *map(str, args)], cwd=self.root,
                           capture_output=True, text=True, timeout=300)
        if ok and r.returncode:
            raise AssertionError(f"{args[0]} failed:\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}")
        return r

    def coverage(self):
        data = json.loads(self("coverage-details").stdout)
        return data, {row["id"]: row for s in data["sections"] for row in s["roles"]}


class ReferencePackagesValidate(unittest.TestCase):
    """All six packages together pass validate with 0 errors in a temporary library."""

    def test_layout_and_markers(self):
        for package in PACKAGES:
            d = REF / package
            self.assertTrue((d / "reservation.json").exists(), package)
            self.assertTrue(list((d / "review_bodies" / "characters").glob("*.json")), package)
            self.assertTrue(list((d / "review_bodies" / "contracts").glob("*.json")), package)
            for p in d.joinpath("review_bodies").rglob("*.json"):
                self.assertIn("EXAMPLE", json.loads(p.read_text(encoding="utf-8")).get("_example", ""), p)
            ids = set(profiles(package))
            res = json.loads((d / "reservation.json").read_text(encoding="utf-8"))
            self.assertEqual(set(res["obligations"]), ids, package)
            self.assertEqual({p.stem for p in (d / "review_bodies" / "characters").glob("*.json")}, ids, package)
            roles = {r for p in profiles(package).values() for r in p["identity"]["roles"]}
            self.assertEqual({p.stem for p in (d / "review_bodies" / "contracts").glob("*.json")}, roles, package)
        self.assertTrue((REF / "p6-rival-partners" / "review_bodies" / "pairs").exists())

    def test_excluded_from_production_scan(self):
        ids = {cid for package in PACKAGES for cid in profiles(package)}
        self.assertFalse(ids & set(npc.load_characters(True)))
        self.assertFalse({p.stem for p in REF.rglob("households/*.json")} & set(npc.load_households()))
        self.assertNotIn(npc.REFERENCE_DIR, npc.CHAR_DIR.parents)

    def test_all_packages_validate(self):
        root, lib = temp_library(self)
        for package in PACKAGES:
            place(lib, package)
        r = Cli(root, lib)("validate", ok=False)
        lines = r.stdout.strip().splitlines()
        self.assertEqual(lines[-1], f"0 errors, {len(KNOWN_WARNINGS)} warnings", r.stdout[-3000:])
        self.assertEqual(set(lines[:-1]), KNOWN_WARNINGS)
        sys.path.insert(0, str(lib))
        try:
            import master_quality_audit as audit
            errors, _, counts = audit.audit(lib, root)
        finally:
            sys.path.remove(str(lib))
        self.assertEqual(set(errors), KNOWN_AUDIT_ERRORS)
        self.assertEqual(counts["complete_profiles"], 12)

    def test_npc27_calendar_and_hooks(self):
        """NPC-27 applies to the fixtures too: canonical weekdays only, every hook backed by a history fact, no
        undocumented specifics or past events (errors and warnings both empty)."""
        from production_npc27 import npc27_findings
        for package in PACKAGES:
            for cid, p in profiles(package).items():
                self.assertEqual(npc27_findings(p), ([], []), cid)

    def test_npc28_example_scores(self):
        from production_contracts import RUBRIC, rubric_total
        for path in REF.glob("*/review_bodies/characters/*.json"):
            self.assertGreaterEqual(rubric_total(json.loads(path.read_text(encoding="utf-8"))["scores"]), 95, path)

    def test_package_contents(self):
        p1 = profiles("p1-guild-receptionist")["npc-imrisa-halun"]
        self.assertEqual(p1["relationships"]["availability"], {"status": "single", "interest": "open", "presentation": "attractive"})
        self.assertEqual(p1["relationships"]["romance"]["style"], "shy_flustered")
        child = profiles("p3-minor-and-guardians")["npc-iolan-hendrach"]
        self.assertTrue(all(v["rating"] == "PG" for v in child["visuals"]["variants"]))
        self.assertFalse({"romance", "availability"} & set(child["relationships"]))
        self.assertNotIn("attractiveness", child["appearance"])
        self.assertEqual({f["relation"] for f in child["relationships"]["family"]}, {"parent"})
        dwarves = profiles("p4-dwarven-household")
        self.assertEqual(len(dwarves), 3)
        self.assertTrue(all(" of Clan " in p["identity"]["full_name"] for p in dwarves.values()))
        cat = profiles("p5-inn-cat")["npc-bellows"]
        self.assertEqual((cat["identity"]["entity_class"], cat["appearance"]["physical_form"]), ("animal", "beast"))
        pair = profiles("p6-rival-partners")
        self.assertTrue(all("s44-business-partners-with-a-long-rivalry" in p["identity"]["roles"] for p in pair.values()))


class IntelligentClassPolicy(unittest.TestCase):
    """Policy 2026-11-25: personality and anti-sameness checks for every intelligent class; R only for intelligent,
    adult, adult-presenting (apparent 20+) humanoid-form characters."""

    def test_spirits_take_personality_checks(self):
        import production_quality as q
        spirit = {"id": "npc-s", "identity": {"entity_class": "spirit", "species": "kind:ghost", "roles": ["r"], "age": 300,
                                              "life_stage": "adult"},
                  "appearance": {"apparent_age": 40, "physical_form": "incorporeal"},
                  "personality": {"traits": {}}, "supernatural": {"nature": "x"}}
        errors, _ = q.quality_findings({"npc-s": spirit}, {}, species={"kind:ghost": {"lifespan": {"adult_at": 0}}}, roles={})
        self.assertTrue(any("temperament_tags" in e for e in errors), errors)
        self.assertFalse(any("speech" in e for e in errors), errors)          # a mute spirit needs no speech block


class EndToEnd(unittest.TestCase):
    """The documented production sequence on package 2 (household of two) and package 6 (pair)."""
    UNITS = {"p2-married-merchants": "u90002", "p6-rival-partners": "u90006"}

    def setUp(self):
        self.root, self.lib = temp_library(self)
        self.cli = Cli(self.root, self.lib)
        self.work = self.root / "work"
        self.work.mkdir()

    def approve_world_and_contracts(self):
        cli = self.cli
        r = cli("approve-world", "--world-id", "reference-world", "--author", "Ana", "--reviewer", "ana",
                "--evidence", "same person", ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("reviewer must differ", r.stderr)
        cli("approve-world", "--world-id", "reference-world", "--author", "world-author", "--reviewer", "world-reviewer",
            "--evidence", "Reference test world: all canonical species, no optional mechanic enabled (NPC-13).")
        roles = sorted({p.stem: p for pkg in self.UNITS for p in (REF / pkg / "review_bodies" / "contracts").glob("*.json")}.items())
        name, path = roles[0]
        r = cli("approve-contract", "--role", name, "--author", "Reviewer", "--reviewer", "REVIEWER",
                "--record", body(path, self.work / "same.json"), ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("reviewer must differ", r.stderr)
        for name, path in roles:
            out = cli("approve-contract", "--role", name, "--author", "contract-author", "--reviewer", "contract-reviewer",
                      "--record", body(path, self.work / f"contract-{name}.json"))
            self.assertIn(f"contracts/executable/{name}.json", out.stdout)
        return [name for name, _ in roles]

    def reserve(self, package):
        res = json.loads((REF / package / "reservation.json").read_text(encoding="utf-8"))
        self.assertEqual(res["unit"], self.UNITS[package])
        cand = self.work / f"{package}-candidates.json"
        cand.write_text(json.dumps({"profiles": profiles(package), "obligations": res["obligations"], "pairs": res["pairs"]}))
        snap = json.loads(self.cli("reserve", "--unit", res["unit"], "--candidates", cand).stdout)
        self.assertEqual(set(snap["people"]), set(profiles(package)))
        return snap

    def review(self, package):
        for path in sorted((REF / package / "review_bodies" / "characters").glob("*.json")):
            self.cli("review-character", "--id", path.stem, "--author", "author-a", "--reviewer", "reviewer-b",
                     "--record", body(path, self.work / f"char-{path.stem}.json"))

    def test_household_and_pair_end_to_end(self):
        cli = self.cli
        roles = self.approve_world_and_contracts()
        snaps = {pkg: self.reserve(pkg) for pkg in self.UNITS}
        self.assertEqual(len(snaps["p6-rival-partners"]["pairs"]), 1)
        for pkg, unit in self.UNITS.items():
            place(self.lib, pkg)
            out = cli("validate", "--unit", unit).stdout
            self.assertIn(f"unit {unit}: {len(profiles(pkg))} characters", out)
            self.assertTrue(out.strip().endswith("0 errors, 0 warnings"), out)

        # Unapproved drafts in open units never count.
        _, rows = cli.coverage()
        self.assertTrue(all(rows[r]["filled"] == 0 for r in roles))

        r = cli("review-character", "--id", "npc-gammet-nettlebank", "--author", "same", "--reviewer", "Same",
                "--record", body(REF / "p2-married-merchants/review_bodies/characters/npc-gammet-nettlebank.json", self.work / "x.json"), ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("reviewer must differ", r.stderr)
        for pkg in self.UNITS:
            self.review(pkg)

        # Reviewed but not closed: still not counted.
        _, rows = cli.coverage()
        self.assertTrue(all(rows[r]["filled"] == 0 for r in roles))

        pair_role = "s44-business-partners-with-a-long-rivalry"
        members = ["npc-bresna-zelvany", "npc-tobbel-kettlegate"]
        pair_body = body(REF / "p6-rival-partners/review_bodies/pairs" / f"{pair_role}.json", self.work / "pair.json")
        r = cli("review-pair", "--role", pair_role, "--members", *members, "--author", "pair-a", "--reviewer", "PAIR-A",
                "--record", pair_body, ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("reviewer must differ", r.stderr)
        cli("review-pair", "--role", pair_role, "--members", *members, "--author", "pair-author", "--reviewer", "pair-reviewer",
            "--record", pair_body)
        _, rows = cli.coverage()
        self.assertEqual(rows[pair_role]["filled"], 0)                    # pair reviewed, unit still open
        # Regression: a household unit closes although an unrelated pair review now exists.
        cli("close", "--unit", "u90002")
        cli("close", "--unit", "u90006")
        data, rows = cli.coverage()
        for r in roles:
            self.assertEqual(rows[r]["filled"], 1, r)
            self.assertEqual(rows[r]["visual_filled"], 0, r)
        self.assertEqual(data["filled"], len(roles))
        self.assertEqual(data["visual_filled"], 0)
        self.assertEqual(data["world_id"], "reference-world")

        for pkg, unit in self.UNITS.items():
            stages = json.loads(cli("stages", "--unit", unit).stdout)
            self.assertEqual(set(stages), set(profiles(pkg)))
            for cid, reached in stages.items():
                self.assertIn("character_review_passed", reached, cid)
                self.assertEqual(reached[-1], "image_prompts_complete", cid)   # authoring done, no image generated

        # Editing a reviewed profile makes its review stale: it drops out of coverage and loses the review stage.
        path = next((self.lib / "NPC").rglob("npc-gammet-nettlebank.json"))
        edited = json.loads(path.read_text(encoding="utf-8"))
        edited["personality"]["living"]["hobby"] = "growing enormous marrows and, lately, prize leeks as well"
        path.write_text(json.dumps(edited, indent=1, ensure_ascii=False), encoding="utf-8")
        _, rows = cli.coverage()
        self.assertEqual(rows["s22-general-store-owner"]["filled"], 0)
        self.assertEqual(rows["s21-food-preserver-pickler"]["filled"], 1)
        self.assertEqual(rows[pair_role]["filled"], 1)
        stages = json.loads(cli("stages", "--unit", "u90002").stdout)
        self.assertNotIn("character_review_passed", stages["npc-gammet-nettlebank"])
        self.assertIn("character_review_passed", stages["npc-sorrel-nettlebank"])


if __name__ == "__main__":
    unittest.main()
