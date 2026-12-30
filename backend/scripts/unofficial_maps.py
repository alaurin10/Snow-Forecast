"""The maps make_unofficial.py reads, and what was decided about each by looking: which lines
are runs, which are runs OpenStreetMap has too, and which way down to keep of several."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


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

    # Only these lines, where a map is taken for a few; and only those that start in this box
    # (west, south, east, north).
    only: frozenset[str] | None = None
    box: tuple[float, float, float, float] | None = None
    # What sort they all are, where folders don't say; and other names for some.
    sort: str = ""
    aka: dict[str, str] = field(default_factory=dict)
    # How far a chute's line may be moved into its gully (metres): more where the lines were
    # drawn with a few long strokes.
    aside: float = 8.0
    # How near another run is the same track (metres): the same goes.
    beside: float = 12.0
    # Drawn as a tour, up and over: only the way down from the highest point is the run.
    from_top: bool = False
    # The folders that hold runs, and what sort: "" in bounds, or "backcountry". None: all.
    folders: dict[str, str] | None = None
    # In bounds, whatever folder they're in.
    in_bounds: frozenset[str] = frozenset()
    # Only lines in this pattern (as it starts) and these colours are runs. None: any.
    pattern: str = ""
    colours: frozenset[str] | None = None
    # Lines that aren't runs, by a word in the name.
    skip: re.Pattern[str] | None = None
    # By the name as drawn, or by the line's id where two have the same.
    rename: dict[str, str] = field(default_factory=dict)
    # Leave out what OpenStreetMap has already, by a like name nearby or along the same line;
    # but for these, which only sound alike.
    new_only: bool = False
    distinct: frozenset[str] = frozenset()
    # Lines shorter than this are left out (metres).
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
            "Stuie's Chute",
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
    shortest=50.0,
)

# Alpental, Source Lake and Snow Lake, and the backcountry round Snoqualmie Pass. Several
# maps have the same classics; each run is from the one that drew it with most care, found by
# laying them all over the lidar. OpenStreetMap has the ski area, and Slot, Snot and Crooked
# Couloirs, the Phantom, Bryant Couloir, Pineapple Pass and Chair Peak's north face.
COULOIRS = re.compile(r"chute|couloir|hallway|gash", re.I)


def backcountry(*only: str, **more: Any) -> Source:
    return Source(
        only=frozenset(only),
        sort="backcountry",
        new_only=True,
        backcountry_chutes=COULOIRS,
        aside=20.0,
        beside=30.0,
        from_top=True,
        **more,
    )


MAPS = {
    "G1KCA0P": CRYSTAL,
    "4151G2K": WHISTLER,
    # "Snoqualmie Pass"
    "5D8D": backcountry(
        "Cache Couloir",
        "Circus Couloir",
        "Lundin South Slope",
        "Melakwa Point West Face",
        "Pineapple Pass South Face",
        "Point 5700 South Face",
        "Snoqualmie East Peak South Face",
        "Snoqualmie North Slope",
        "Snow Lake Divide North Shot",
    ),
    # "Snoqualmie Pass Ski Tours"
    "N44A": backcountry(
        "Gem Creek",
        "Roosevelt East Face",
        "Roosevelt SE Chute",
        rename={"Roosevelt E Face": "Roosevelt East Face"},
    ),
    # "Alpental Backcountry"
    "4APDE": backcountry("Bryant Col NE Shoulder", "Oyster Couloir", "Patrick's Run"),
    # "Central Cascades: Alpental Skis"
    "J4AD": backcountry("Phantom Trees"),
    # "Snoqualmie Pass", an earlier run list by the author of the next
    "1C95": backcountry("Cocaine Couloir"),
    # "Snoqualmie Pass Run List": the rest of the pass
    "UV93K": Source(
        box=(-121.53, 47.36, -121.27, 47.53),
        # On from the foot of Snoqualmie's North Slope, which it comes down first.
        laps={"Middle Fork": [*range(7, 15)]},
        sort="backcountry",
        new_only=True,
        backcountry_chutes=COULOIRS,
        aside=20.0,
        beside=30.0,
        from_top=True,
        skip=re.compile(
            r"\b(access|appr?oa?ch|appraoch|ascent|circumnavigation|connect|return|route|traverse|up)\b"
            r"|\?|cat walk|^(down|shr .*|cave ridge var|lower cave ridge|cave ridge"
            r"|upper commonwealth|kendall path|big snow.*|overcoat.*|mt\. daniel|jolly mt\."
            r"|sasse .*|keechelus ridge|oster couloir"
            # On the runs OpenStreetMap has, by other names.
            r"|chair pk basin|lower draft dodger|upper draft dodger ridge|magnolia couloir"
            r"|pineapple basin|phantom slide|no fog|unicorn)$",
            re.I,
        ),
        rename={
            "Chair Col direct Norh Slope": "Chair Col North Slope",
            "Henry's Glades 1": "Henry's Glades I",
            "Humback Mountain East FAce": "Humpback Mountain East Face",
            "KK 2 Lower Kendall Lake": "Lower Kendall Lake",
            # It runs southwest; the author's earlier map has it as "KS SW Shot 2".
            "KS East": "Kendall Stump SW Shot",
            "KS SE Shot": "Kendall Stump SE Shot",
            "Kendall Trees main": "Kendall Trees",
            "Lake Liilian": "Lake Lillian",
            "Lundin SE Shoulder glades": "Lundin SE Shoulder Glades",
            "Middel Fork": "Middle Fork",
            "Not so Super Steep": "Not So Super Steep",
            "Old Growth skiing": "Old Growth",
            "Rebecca's trees": "Rebecca's Trees",
            "Redder Glades (Lundin-Red Bowl)": "Redder Glades",
            "Rib Var North Slope": "North Slope Rib",
            "Sptizer's Hidden Couloir": "Spitzer's Hidden Couloir",
            "SudWest Face": "Southwest Face",
            "Wright's First Flight (South Face)": "Wright's First Flight",
        },
        aka={
            "Avalanche Mountain SW Face": "Thunder Peak SW Face",
            "The Biznatch Couloir": "Cupcake Couloir",
        },
    ),
    # Mount Rainier: Paradise and the Tatoosh, the Cowlitz Chimneys, and the long ways down
    # the mountain. Mostly "Crystal and Paradise ski touring map", which has the backcountry
    # next to Crystal Mountain too (Bullion Basin, Basin Lake, Sheep Lake).
    # "Mount Rainier: Zipper & Fly Couloir Skis"
    "HM87": backcountry("The Fly", "The Zipper"),
    "P8V8": Source(
        sort="backcountry",
        new_only=True,
        backcountry_chutes=COULOIRS,
        aside=20.0,
        beside=30.0,
        from_top=True,
        # Dog Leg Couloir is Crystal's Dogleg.
        skip=re.compile(r"approach|^(the (fly|zipper) couloir|dog leg couloir)$", re.I),
        rename={
            "AV 1": "Alta Vista",
            "GG East": "Golden Gate East",
            "GG West": "Golden Gate West",
            "Main Slide path": "Main Slide Path",
            "Rock n Roll": "Rock 'n' Roll",
            "Shane's straightline": "Shane's Straightline",
            "Smaller Slide path": "Smaller Slide Path",
        },
    ),
    # "Mount Rainier East Side Skiing"
    "4VF1": backcountry(
        "Banshee Couloir",
        "Cowlitz Main Couloir",
        "Cowlitz South Couloir 1",
        "Cowlitz South Couloir 2",
        "Sarvant Glacier",
        rename={"Banshee Couloir to Sarvant Glacier": "Banshee Couloir"},
    ),
    # "Mount Rainier: Fuhrer Finger Ski"
    "5V29": backcountry("Fuhrer Finger", rename={"Descent (PowerProject GPX)": "Fuhrer Finger"}),
    # "Rainier Routes"
    "0TK5": backcountry("Muir Snowfield"),
    # "Mount Rainier"
    "N21P": backcountry("Nisqually Chutes"),
    # "Mount Rainier Paradise Touring"
    "PCLQ": backcountry("Paradise Glacier", rename={"Paradise Glacier Ascent": "Paradise Glacier"}),
    # "Cascades Trip"
    "27GU": backcountry(
        "Emmons Glacier",
        "Interglacier",
        "Van Trump",
        laps={"Van Trump": [*range(2, 27)]},  # not the traverse in from the Wilson Glacier
        rename={
            "1eb0f3f4-4ab0-4508-8941-b7043cedbe8f": "Interglacier",
            "Emmons": "Emmons Glacier",
        },
    ),
    # "WA Backcountry ski map"
    "78KU": backcountry("Devil's Dip", "Fryingpan Creek Couloir"),
    # Mount Baker and Shuksan. "Mt Baker Backcountry Ski Touring Routes": the ways down in
    # red, the ways up in yellow. The next two fill in what it lacks.
    "CGG39MU": Source(
        sort="backcountry",
        colours=frozenset({"#FF0000"}),
        new_only=True,
        skip=re.compile(r"ascent$", re.I),
        backcountry_chutes=COULOIRS,
        aside=20.0,
        beside=30.0,
        from_top=True,
        rename={
            "10 Minute": "10 Minute Trees",
            "5 Minute": "5 Minute Trees",
            "East Gully": "Herman East Gully",
            "Guidos Glades": "Guido's Glades",
            "Huntoon": "Huntoon Point",
            "Martha's": "Martha's Ladder",
            "North Face": "Shuksan North Face",
        },
        aka={
            "Corona Bowl": "New School",
            "Heart Shaped Box": "Gargoyle",
            "Paradise Valley": "Paradise Gully",
            "Secret Bowl": "Entrance Exam",
        },
    ),
    # "Table Mountain Circumnavigation", which has the whole area's
    "GV5DUV0": backcountry(
        "Boulder Glacier",
        "Coleman Headwall",
        "Crystal Wall",
        "Jagged Peak",
        "Park Glacier Headwall",
        "Ruth Mountain",
        "Squak Glacier",
        "Thunder Glacier",
        rename={"Ruth": "Ruth Mountain"},
    ),
    # "Baker Area Backcountry Routes"
    "4T07": backcountry(
        "Cheapskate Bowl",
        "Coleman Deming",
        "Curtis Glacier Central",
        "Curtis Glacier Headwall",
        "Curtis Glacier North",
        "Curtis Glacier South",
        "East Lodge Ridge",
        "Easton Glacier",
        "Hanging Glacier",
        "Hanging Glacier Headwall",
        "Hanging Glacier Left",
        "Hanging Glacier Right",
        "Hemispheres West",
        "Herman East Face",
        "Herman North Face",
        "Hoy!",
        "Huntoon Point East",
        "Master Slater",
        "North Buttress Couloir",
        "Shuksan North Face West",
        "Shuksan Southwest Left",
        "Shuksan Southwest Right",
        "Stoneman Couloir",
        "Sulphide Glacier",
        "Swift Gully",
        "Table Mountain South Face",
        "The Beast",
        "The Line",
        "White Salmon Headwall",
        distinct=frozenset({"Shuksan North Face West"}),
        rename={
            # The climbers' lines from the summit, not the long approaches by the same name.
            "Baker-Coleman Deming": "Coleman Deming, lower",
            "Baker-Coleman Deming Summit Route": "Coleman Deming",
            "Baker-Easton Climbing Route": "Easton Glacier",
            "Baker-Easton Glacier": "Easton Glacier approach",
            "Baker-Huntoon Point E": "Huntoon Point East",
            "Baker-N Face Herman": "Herman North Face",
            "Baker-S Face Table": "Table Mountain South Face",
            "Shuksan-HG Headwall": "Hanging Glacier Headwall",
            "Shuksan-HG Left": "Hanging Glacier Left",
            "Shuksan-HG Right": "Hanging Glacier Right",
            "Shuksan-NF West": "Shuksan North Face West",
            "Shuksan-Southwest Left": "Shuksan Southwest Left",
            "Shuksan-Southwest Right": "Shuksan Southwest Right",
            "Shuksan-Sulfide Glacier Route": "Sulphide Glacier",
            **{
                f"Baker-{n}": n
                for n in (
                    "Cheapskate Bowl",
                    "East Lodge Ridge",
                    "Hemispheres West",
                    "Herman East Face",
                    "Hoy!",
                    "Master Slater",
                    "Stoneman Couloir",
                    "Swift Gully",
                    "The Beast",
                    "The Line",
                )
            },
            **{
                f"Shuksan-{n}": n
                for n in (
                    "Curtis Glacier Central",
                    "Curtis Glacier Headwall",
                    "Curtis Glacier North",
                    "Curtis Glacier South",
                    "Hanging Glacier",
                    "North Buttress Couloir",
                    "White Salmon Headwall",
                )
            },
        },
    ),
    # "Mount Baker"
    "B05A0": backcountry("Powder Park 2"),
    # Stevens Pass: "Stevens Pass Run List", all backcountry, with its ways up in the same red.
    "8A1R4": Source(
        sort="backcountry",
        new_only=True,
        backcountry_chutes=COULOIRS,
        aside=20.0,
        beside=30.0,
        from_top=True,
        skip=re.compile(
            r"uptrack|approach| up$|^uptack|^backside up|exit$|^(resort entry|skyline road)$"
            r"|^not reccomneded$",
            re.I,
        ),
        rename={
            "7424487f-ad22-4071-b75d-fc61a1820883": "Susan Jane South Face",
            "dcc7659b-d0ee-4a23-a6b2-47067c3e33ec": "Lichtenberg South Face",
            "Arrowhead W Face": "Arrowhead West Face",
            "Backside 1": "Yodelin Backside",
            "Center Bowl": "Yodelin Center Bowl",
            "East Face Tye": "Tye East Face",
            "East Peak Descent": "Solstice East Peak",
            "Fluer D' Lis": "Fleur-de-Lis",
            "Jim Hill N Bowl": "Jim Hill North Bowl",
            "Mega Burn": "Dirtyface Mega Burn",
            "Mini-Gully": "Mini Gully",
            "N Face Josephine": "Josephine North Face",
            "NE Bowl": "Skyline NE Bowl",
            "NW Bowl": "Skyline NW Bowl",
            "North Trees": "Yodelin North Trees",
            "Regular Run": "Dirtyface Regular Run",
            "S Face Jospehine": "Josephine South Face",
            "SE Bowl Tunnel": "Tunnel Creek SE Bowl",
            "SW Face": "Lichtenberg SW Face",
            "See Yo": "See-Yo",
            "South Face MacC": "McCausland S Face",
            "South Glades": "Lichtenberg South Glades",
            "South Gully": "Dirtyface South Gully",
            "Tunnel Creek Main": "Tunnel Creek",
            "Tye N face": "Tye North Face",
            "Upper Face": "Dirtyface Upper Face",
            "West Trees": "Susan Jane West Trees",
            "Wyerhauser Clear Cuts": "Weyerhaeuser Clear Cuts",
            "backside burn": "Backside Burn",
        },
        aka={"Exit Chute": "Pencil Chute", "Xmas Bowl": "Christmas Tree Bowl"},
    ),
    # "Stevens Pass"
    "39J2": backcountry(
        "Skyline Southeast Glades",
        rename={"DOWN: Southeast glades": "Skyline Southeast Glades"},
    ),
    # The North Cascades. Nobody has drawn a run list here, so these are from maps of tours,
    # each cut to its way down. "WA Pass Ski Ideas"
    "KE07": backcountry(
        "Buttcrack",
        "Gilbert Couloir",
        "Hinkhouse",
        "Sloping Couloir",
        "Spire Gully",
        "Whistler Couloir",
        laps={
            "Gilbert Couloir": [8, 9, 10],
            "Hinkhouse": [*range(8, 14)],
            "Spire Gully": [5, 6, 7, 8],
        },
    ),
    # "Washington Ski Tours (Eric's)"
    "56A2": backcountry(
        "Arachnophobia",
        "Birthday Tour",
        "Black Peak South Face",
        "Boston Basin",
        "Cascade-Johannesburg Couloir",
        "Delancey Ridge",
        "Early Winters",
        "Eldorado",
        "Hidden Lake Peaks",
        "Jeanita Lake",
        "Lower Pyramid Peak",
        "Mesahchie Glacier",
        "Neve Glacier",
        "Sahale Arm",
        "Silver Star Glacier",
        "Snowking Mountain",
        laps={
            "Arachnophobia": [14, 13, 12, 11, 10],
            "Birthday Tour": [*range(6, 12)],
            "Black Peak South Face": [11, 10, 9, 8],
            "Hidden Lake Peaks": [5, 4, 3, 2, 1, 0],
            "Mesahchie Glacier": [7, 8, 9],
            "Neve Glacier": [16, 15, 14, 13],
            "Sahale Arm": [*range(12, 3, -1)],
            "Snowking Mountain": [15, 14, 13, 12, 11, 10],
        },
        aka={"Arachnophobia": "Spider Mountain North Face"},
        rename={
            "Black Peak: South Face and Last Chance Pass": "Black Peak South Face",
            "Delancy Ridge": "Delancey Ridge",
            "Lower Pyramid Peak Descent": "Lower Pyramid Peak",
            "Mesahchie Peak: Mesahchie Glacier": "Mesahchie Glacier",
            "Sahale Arm/Peak": "Sahale Arm",
            "Silver Star Mt": "Silver Star Glacier",
            "Snowking Mt": "Snowking Mountain",
            "Spider Mountain: North Face (Arachnophobia)": "Arachnophobia",
            "Washington Pass Birthday Tour": "Birthday Tour",
        },
    ),
    # "North Cascades: Ruby Mountain Ski"
    "QPFD": backcountry(
        "Ruby Mountain North",
        "Ruby Mountain Northeast",
        "Ruby Mountain South",
        rename={
            "Descent 1": "Ruby Mountain North",
            "Descent 2": "Ruby Mountain Northeast",
            "Descent 3": "Ruby Mountain South",
        },
    ),
    # "Boston Basin"
    "MGBJ": backcountry("Quien Sabe Glacier", rename={"Quien Sabe": "Quien Sabe Glacier"}),
    # "Ice Cap Slam"
    "15J6": backcountry("Lost Your Marbles", rename={"Lost your Marbles": "Lost Your Marbles"}),
}
