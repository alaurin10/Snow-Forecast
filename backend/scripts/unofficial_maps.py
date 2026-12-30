"""The maps make_unofficial.py reads, and what was decided about each by looking: which lines
are runs, which are runs OpenStreetMap has too, and which way down to keep of several."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Source:
    """One CalTopo map. Names are ours, once cleaned (make_unofficial.clean_name)."""

    # Runs OpenStreetMap has too, drawn whole here: our name and its name.
    same: dict[str, str] = field(default_factory=dict)
    # Lines drawn as several laps, climbs back up and all: the corners (of the simplified
    # line) that make one way down, chosen by their heights.
    laps: dict[str, list[int]] = field(default_factory=dict)
    # Not chutes, though some of their ground is steep: drawn to the end, as is anything
    # long; by name, or by a word in it.
    whole: frozenset[str] = frozenset()
    whole_words: re.Pattern[str] | None = None
    # Out of bounds the way down matters, so only what's called a chute ends like one.
    backcountry_chutes: re.Pattern[str] | None = None

    # The folders that hold runs, and what sort: "" in bounds, or "backcountry". None: all.
    folders: dict[str, str] | None = None
    # In bounds, whatever folder they're in.
    in_bounds: frozenset[str] = frozenset()
    # Only lines in this pattern (as it starts) and these colours are runs. None: any.
    pattern: str = ""
    colours: frozenset[str] | None = None
    # Lines and pins that aren't runs or features, by a word in the name.
    skip: re.Pattern[str] | None = None
    rename: dict[str, str] = field(default_factory=dict)
    # Leave out what OpenStreetMap has already, by a like name nearby or along the same line;
    # but for these, which only sound alike.
    new_only: bool = False
    distinct: frozenset[str] = frozenset()
    # Pins with a name are drawn as spots; so are lines shorter than this (metres).
    spots: bool = False
    spot_skip: re.Pattern[str] | None = None
    shortest: float = 0.0


# Crystal Mountain ("Crystal FATMAP Rip"). `same` was compared line by line on 30 Dec 2026.
CRYSTAL = Source(
    same={
        "Appliance Store": "Appliance Store",
        "Boxcar": "Boxcar",
        "Brain Damage": "Brain Damage",
        "Chairline Left": "Chairline Left",
        "Chairline Right": "Chairline Right",
        "Damn Fine Forest": "Damn Fine Forest",
        "Divider Chute": "Divider Chute",
        "Frisco": "Frisco",
        "Hourglass": "Hourglass",
        "K2": "K2",
        # OpenStreetMap's Last Scream is another line, 70 m west; this one is its Elevator Shaft.
        "Last Scream": "Elevator Shaft",
        "Lower Niagara's Chute": "Niagaras",
        "Neanderthal Rocks": "Neanderthal",
        "OO Left": "Double Ought's Left",
        "OO Right": "Double Ought's Right",
        "Powder 8s": "Powder 8s",
        "Powder Bowl Lower Field": "Lower Field",
        "Powder Bowl Upper Field": "Upper Field",
        "Rabbit Ears": "Rabbit Ears",
        "Screaming Baby": "Screaming Babies",
        "SE King Right Upper Field": "SE Right",
        "Summit Chute": "Summit Chute",
        "The Doors": "The Doors",
        "Threeway Exit Chute": "Three Way Exit Chute",
        "Throne Chute A": "Hamburger",
        "Watch Out For Livestock": "Watch Out for Livestock",
    },
    laps={
        "Crystal Myth": [*range(0, 7)],
        "Joe's Badass Shoulder": [*range(12, 17), 9, 10, 11],
        "Little AK": [*range(0, 7)],
        "OO Right": [*range(0, 3), *range(14, 25)],
        "Omas and Opas": [*range(0, 11)],
        "Pinball Face": [0, 1, 2],
        "Queen Elbow": [0, 1, 2, *range(4, 10)],
        "SE Right Lower Field": [*range(0, 3), *range(14, 25)],
        "Snag Chute": [*range(7, 14), 3, 4],
        "The Doors": [*range(0, 6), *range(23, 27)],
    },
    whole=frozenset(
        {
            "Boxcar",
            "Damn Fine Forest",
            "Elizabeth Lake (Run)",
            "SE Right Lower Field",
            "Sparkle Trees",
            "The Doors",
        }
    ),
)

# Whistler Blackcomb and the Spearhead ("WHISTLER BLACKCOMB & BACKCOUNTRY"), in bounds and
# out. Its author marks runs with an arrow, in black, red or light blue; traverses are plain
# dark blue, closures orange. OpenStreetMap has most of the resort, as good or better, so
# only what it lacks is taken.
WHISTLER = Source(
    folders={"Resort Runs": "", "Spearhead Lines": "backcountry"},
    in_bounds=frozenset(  # Flute Bowl's, filed with the backcountry beyond it
        {
            "Cornice North",
            "Flute Main",
            "Flute Main 1",
            "Flute Main 2",
            "Lesser Flute Roll",
            "North Chute",
            "Shoulder Rocks",
            "Stuie's Chute",
            "Stuie's Rocks",
        }
    ),
    pattern="M-5 8 L0",
    colours=frozenset({"#000000", "#FF0000", "#009AFF"}),
    new_only=True,
    distinct=frozenset(
        {
            "Air Jordan",
            "Chamonix Chute North",
            "Chamonix Chute South",
            "Circle Chute",
            "Cougar Chutes L",
            "Diamond Roll",
            "Double Rubble Chute",
            "Headwall Chute",
            "Headwall West",
            "Lakeside Centre",
            "Lesser Flute Roll",
            "Sapphire Chutes 3",
            "Sucker Chute",
            "Surprise Right",
            "Whistler Roll",
        }
    ),
    skip=re.compile(
        r"\b(access|alt|approach|entry|entrance|feeder|fence|hike|line|park|potential|road|rope"
        r"|tar?ve?rse|traverse|trail|windrow)\b|\?|back inbounds|boundary|first pitch|easier route"
        r"|easy route|egress|wind lip|^(chute|cliffs|g\.?s\.?|murphy's|my line|shortcut|triangle"
        r"|to .*|doom|gloom|glacier cirque|west mor.*|saferoute chute|north face low"
        r"|a\.p\..*|harmony horseshoe.*|the baggers.*|cockalorum.*|[ew] flute chute|c flute chute"
        r"|pony trail.*|\(chuting gallery\)|enchanted .*|chipmunk"
        # OpenStreetMap's by other names: Hawaii 5-0, Diamond Bowl Left Entrance, Peak to
        # Creek - Upper, James Brown, Stuie's Slope.
        r"|hawaii five-o|helter skelter|upper peak to creek|james brown pitch|stuie's main)$",
        re.I,
    ),
    rename={
        "Appostles": "The Apostles",
        "Chekamus": "Cheakamus",
        "Corni North": "Cornice North",
        "Mount Torey": "Mount Trorey",
        "Shooting Gallery (Chuting Gallery)": "Shooting Gallery",
        "Spearman (Spearhead Glacier)": "Spearman",
        "Trorey Galcier": "Trorey Glacier",
    },
    whole_words=re.compile(
        r"\b(bowl|centre|cruiser|face|flute|glacier|glades|pass|quiver|ridge|roll|shoulder"
        r"|side|timber|trees|adagio)\b",
        re.I,
    ),
    backcountry_chutes=re.compile(
        r"chute|couloir|shaft|hourglass|austrian magic|angel's gown|stairmaster|foon alley", re.I
    ),
    spots=True,
    # Buildings, roads, start and work sites, notes to self, jumps' parts and summits.
    spot_skip=re.compile(
        r"heli|no!|creek|maybe|gun|^g\d$|^rock \d$|triplex|office|booth|first aid|\bhut\b|inn$"
        r"|inn?ukshuk|shack|factory|plot|\bwx\b|\bblue (road|uplift|velvet)|road|trail|track"
        r"|crossing|tower|twr|start|corner$|flats|gate|loop|reservoir|resevoir|cat lake"
        r"|summit|midway|midstation|appox|approach|granville|windrow|pillow|cornice (east|west)"
        r"|\balt\b|^(id|low|high|lower|long|hard|dirty|hit lap|clc|bk|kgb|ky|mons)( .*)?$"
        r"|feltcher|vail virgin|sign ?line|rhapsody bowl|camel back|little whistler|flute low"
        r"|infrequent performer|haole|oakley|joker|mumbling|sunbowl|north chute|hollywood"
        r"|headwall high|women's|upper franz|^cc$",
        re.I,
    ),
    shortest=70.0,
)

MAPS = {"G1KCA0P": CRYSTAL, "4151G2K": WHISTLER}
