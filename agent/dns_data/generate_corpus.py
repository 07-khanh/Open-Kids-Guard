"""Rebuild safe lab fixtures. Never resolve these names or infer real content.

Each reserved example entry has an explicit simulated category, reviewed by
scenario. This is a lab classification table, not a claim about public sites.
"""
import csv
import json
from pathlib import Path


ROOT = Path(__file__).parent
SCENARIOS = {
    "education": "school library dictionary algebra geometry history science geography reading writing spelling coding astronomy biology chemistry physics music art museum archive classroom homework language vocabulary mathematics robotics ecology geology ocean weather tutorial course lesson research worksheet textbook practice discovery learning academy".split(),
    "entertainment": "cartoons stories puppets songs crafts drawing coloring puzzles animation comics fairytales animals nature adventure bedtime singalong origami painting clay dance theatre jokes riddles magic cooking gardening travel trains dinosaurs space ocean forest safari aquarium zoo playground festivals hobbies storytelling family".split(),
    "social": "friends chat community groups messages photos sharing feed profiles circles clubs forums teams neighbors classmates followers comments reactions posts threads channels streams rooms hangout meetup network timeline status stories contacts invitations notifications conversations discussions boards voices connections updates lounge".split(),
    "games": "racing building blocks chess checkers cards platform arcade maze puzzle strategy simulation farm sports soccer basketball tennis golf bowling hockey skating flying driving sailing fishing crafting mining quest adventure fantasy castle tower village planet island railway battle arena multiplayer sandbox".split(),
    "age_inappropriate": "restricted01 restricted02 restricted03 restricted04 restricted05 restricted06 restricted07 restricted08 restricted09 restricted10 restricted11 restricted12 restricted13 restricted14 restricted15 restricted16 restricted17 restricted18 restricted19 restricted20 restricted21 restricted22 restricted23 restricted24 restricted25 restricted26 restricted27 restricted28 restricted29 restricted30 restricted31 restricted32 restricted33 restricted34 restricted35 restricted36 restricted37 restricted38 restricted39 restricted40".split(),
    "unclassified": "unknown01 unknown02 unknown03 unknown04 unknown05 unknown06 unknown07 unknown08 unknown09 unknown10 unknown11 unknown12 unknown13 unknown14 unknown15 unknown16 unknown17 unknown18 unknown19 unknown20 unknown21 unknown22 unknown23 unknown24 unknown25 unknown26 unknown27 unknown28 unknown29 unknown30 unknown31 unknown32 unknown33 unknown34 unknown35 unknown36 unknown37 unknown38 unknown39 unknown40".split(),
}


# Safe real public apex domains already reviewed in categories.csv for live
# Windows DNS acceptance (zero false positives on real educational domains,
# real social/games blocking under age 6-11 defaults). Adult/age-inappropriate
# entries remain strictly reserved .example placeholders per SPEC F2.
REAL_CORPUS = {
    "education": [
        "khanacademy.org", "wikipedia.org", "wikimedia.org", "wiktionary.org", "wikibooks.org",
        "gutenberg.org", "archive.org", "openlibrary.org", "nasa.gov", "britannica.com",
        "dictionary.com", "duolingo.com", "code.org", "desmos.com", "geogebra.org",
        "mit.edu", "edx.org", "coursera.org", "ted.com", "moet.gov.vn",
    ],
    "child_entertainment": [
        "pbskids.org", "sesamestreet.org", "nickjr.com", "disney.com", "lego.com",
        "pocoyo.com", "bluey.tv", "scholastic.com", "highlights.com", "crayola.com",
    ],
    "social_media": [
        "facebook.com", "instagram.com", "tiktok.com", "snapchat.com",
        "discord.com", "reddit.com", "pinterest.com", "x.com",
    ],
    "games": [
        "roblox.com", "minecraft.net", "fortnite.com", "epicgames.com",
        "steampowered.com", "poki.com", "chess.com",
    ],
    "blocked_social_20": [
        "facebook.com", "instagram.com", "threads.net", "threads.com", "tiktok.com",
        "snapchat.com", "discord.com", "reddit.com", "pinterest.com", "tumblr.com",
        "x.com", "twitter.com", "whatsapp.com", "messenger.com", "telegram.org",
        "t.me", "signal.org", "zalo.me", "viber.com", "line.me",
    ],
    "blocked_games_20": [
        "roblox.com", "minecraft.net", "fortnite.com", "epicgames.com", "steampowered.com",
        "steamcommunity.com", "gog.com", "itch.io", "poki.com", "crazygames.com",
        "coolmathgames.com", "chess.com", "lichess.org", "chesskid.com", "nintendo.com",
        "pokemon.com", "leagueoflegends.com", "playvalorant.com", "riotgames.com", "ea.com",
    ],
}


def generate():
    groups = {category: [f"{label}-{category.replace('_', '-')}.example" for label in labels]
              for category, labels in SCENARIOS.items()}
    # Rebuild only simulated rows; preserve the independently reviewed real
    # directory rather than silently discarding it when refreshing fixtures.
    curated = []
    if (ROOT / 'categories.csv').exists():
        with (ROOT / 'categories.csv').open(newline='', encoding='utf-8') as source:
            curated = [row for row in csv.DictReader(source) if not row['domain'].endswith('.example')]
    curated_map = {row['domain']: row['category'] for row in curated}
    with (ROOT / "categories.csv").open("w", newline="", encoding="utf-8") as target:
        writer = csv.writer(target, lineterminator='\n')
        writer.writerow(["domain", "category", "provenance"])
        for category, domains in groups.items():
            for domain in domains:
                writer.writerow([domain, category, "reserved example; simulated lab classification"])
        for row in curated:
            writer.writerow([row['domain'], row['category'], row['provenance']])
    for key, expected_cat in (
        ("education", "education"),
        ("child_entertainment", "entertainment"),
        ("social_media", "social"),
        ("games", "games"),
        ("blocked_social_20", "social"),
        ("blocked_games_20", "games"),
    ):
        missing = [d for d in REAL_CORPUS[key] if curated_map.get(d) != expected_cat]
        if missing:
            raise ValueError(f"REAL_CORPUS[{key}] missing from categories.csv ({expected_cat}): {missing}")
    corpus = {
        "education": REAL_CORPUS["education"],
        "child_entertainment": REAL_CORPUS["child_entertainment"],
        "social_media": REAL_CORPUS["social_media"],
        "games": REAL_CORPUS["games"],
        "doh": ["dns.google", "cloudflare-dns.com", "mozilla.cloudflare-dns.com", "dns.quad9.net", "doh.opendns.com"],
        "simulated_blocked_10": groups["age_inappropriate"][:10],
        "blocked_50": REAL_CORPUS["blocked_social_20"] + REAL_CORPUS["blocked_games_20"] + groups["age_inappropriate"][:10],
    }
    (ROOT / "corpus.json").write_text(json.dumps(corpus, indent=2) + "\n")
    (ROOT / "doh.txt").write_text("# Known endpoints; exact labels and subdomains only. No requests are made.\n" + "\n".join(corpus["doh"]) + "\n")


if __name__ == "__main__":
    generate()
