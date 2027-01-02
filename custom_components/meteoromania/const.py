from homeassistant.const import Platform

DOMAIN = 'meteoromania'
CONF_COUNTY = 'county'

PLATFORMS = [Platform.BINARY_SENSOR]

# Base path of the local endpoint that serves the recoloured warning maps.
MAP_URL_BASE = "/api/meteoromania/map"

# ``type`` of the short-term alerts, which come from a feed of their own.
NOWCASTING_WARNING = "AVERTIZARE NOWCASTING"
NOWCASTING_WATCH = "ATENȚIONARE NOWCASTING"

# Romanian counties mapped to region keywords used in ANM weather warnings.
# Each entry: county name -> list of terms that, when found in a warning's text,
# indicate the warning is relevant for that county.
COUNTY_KEYWORDS: dict[str, list[str]] = {
    "Alba":              ["Alba", "Transilvania", "Transilvaniei", "Munții Apuseni", "Apuseni", "intracarpatice"],
    "Arad":              ["Arad", "Crișana", "Crișanei", "Munții Apuseni", "Apuseni"],
    "Argeș":             ["Argeș", "Arges", "Muntenia", "Munteniei", "Carpații Meridionali", "Carpaților Meridionali"],
    "Bacău":             ["Bacău", "Bacau", "Moldova", "Moldovei", "Carpații Orientali", "Carpaților Orientali"],
    "Bihor":             ["Bihor", "Crișana", "Crișanei", "Munții Apuseni", "Apuseni"],
    "Bistrița-Năsăud":  ["Bistrița-Năsăud", "Bistrita-Nasaud", "Bistrița", "Transilvania", "Transilvaniei", "Carpații Orientali", "Carpaților Orientali", "intracarpatice"],
    "Botoșani":          ["Botoșani", "Botosani", "Moldova", "Moldovei"],
    "Brașov":            ["Brașov", "Brasov", "Transilvania", "Transilvaniei", "Carpații de Curbură", "Curbură", "Carpații Orientali", "Carpaților Orientali", "intracarpatice"],
    "Brăila":            ["Brăila", "Braila", "Muntenia", "Munteniei"],
    "București":         ["București", "Bucuresti", "Muntenia", "Munteniei", "Ilfov"],
    "Buzău":             ["Buzău", "Buzau", "Muntenia", "Munteniei", "Carpații de Curbură", "Curbură"],
    "Călărași":          ["Călărași", "Calarasi", "Muntenia", "Munteniei"],
    "Caraș-Severin":     ["Caraș-Severin", "Caras-Severin", "Banat", "Banatului", "Carpații Meridionali", "Carpaților Meridionali"],
    "Cluj":              ["Cluj", "Transilvania", "Transilvaniei", "Munții Apuseni", "Apuseni", "intracarpatice"],
    "Constanța":         ["Constanța", "Constanta", "Dobrogea", "Dobrogei", "litoral"],
    "Covasna":           ["Covasna", "Transilvania", "Transilvaniei", "Carpații de Curbură", "Curbură", "Carpații Orientali", "Carpaților Orientali", "intracarpatice"],
    "Dâmbovița":         ["Dâmbovița", "Dambovita", "Muntenia", "Munteniei", "Carpații Meridionali", "Carpaților Meridionali"],
    "Dolj":              ["Dolj", "Oltenia", "Olteniei"],
    "Galați":            ["Galați", "Galati", "Moldova", "Moldovei"],
    "Giurgiu":           ["Giurgiu", "Muntenia", "Munteniei"],
    "Gorj":              ["Gorj", "Oltenia", "Olteniei", "Carpații Meridionali", "Carpaților Meridionali"],
    "Harghita":          ["Harghita", "Transilvania", "Transilvaniei", "Carpații Orientali", "Carpaților Orientali", "intracarpatice"],
    "Hunedoara":         ["Hunedoara", "Transilvania", "Transilvaniei", "Carpații Meridionali", "Carpaților Meridionali", "Munții Apuseni", "Apuseni", "intracarpatice"],
    "Ialomița":          ["Ialomița", "Ialomita", "Muntenia", "Munteniei"],
    "Iași":              ["Iași", "Iasi", "Moldova", "Moldovei"],
    "Ilfov":             ["Ilfov", "Muntenia", "Munteniei", "București", "Bucuresti"],
    "Maramureș":         ["Maramureș", "Maramures", "Carpații Orientali", "Carpaților Orientali"],
    "Mehedinți":         ["Mehedinți", "Mehedinti", "Oltenia", "Olteniei"],
    "Mureș":             ["Mureș", "Mures", "Transilvania", "Transilvaniei", "Carpații Orientali", "Carpaților Orientali", "intracarpatice"],
    "Neamț":             ["Neamț", "Neamt", "Moldova", "Moldovei", "Carpații Orientali", "Carpaților Orientali"],
    "Olt":               ["Olt", "Oltenia", "Olteniei"],
    "Prahova":           ["Prahova", "Muntenia", "Munteniei", "Carpații de Curbură", "Curbură", "Carpații Meridionali", "Carpaților Meridionali"],
    "Sălaj":             ["Sălaj", "Salaj", "Transilvania", "Transilvaniei"],
    "Satu Mare":         ["Satu Mare", "Maramureș", "Maramures"],
    "Sibiu":             ["Sibiu", "Transilvania", "Transilvaniei", "Carpații Meridionali", "Carpaților Meridionali", "intracarpatice"],
    "Suceava":           ["Suceava", "Moldova", "Moldovei", "Bucovina", "Bucovinei", "Carpații Orientali", "Carpaților Orientali"],
    "Teleorman":         ["Teleorman", "Muntenia", "Munteniei"],
    "Timiș":             ["Timiș", "Timis", "Banat", "Banatului"],
    "Tulcea":            ["Tulcea", "Dobrogea", "Dobrogei", "Delta Dunării"],
    "Vâlcea":            ["Vâlcea", "Valcea", "Oltenia", "Olteniei", "Carpații Meridionali", "Carpaților Meridionali"],
    "Vaslui":            ["Vaslui", "Moldova", "Moldovei"],
    "Vrancea":           ["Vrancea", "Moldova", "Moldovei", "Carpații de Curbură", "Curbură", "Carpații Orientali", "Carpaților Orientali"],
}

# Patterns that indicate a nationwide warning (always relevant).
NATIONWIDE_PATTERNS = [
    "toate regiunile",
    "toată țara",
    "toata tara",
    "întreg teritoriul",
    "întreaga țară",
    "întregul teritoriu",
]

# When a warning gives its affected zones only as "conform textului și hărții"
# (see the text and the map) instead of an explicit region/county list, the
# situation is broad and cannot be localized from a keyword list - treat it as
# relevant for every county so an area-wide alert is never filtered out.
UNLOCALIZED_ZONE_MARKERS = [
    "conform textului",
]

# Label for an informare whose text matches no known phenomenon and has no title.
GENERIC_NOTICE_LABEL = "Weather notice"

# Map Romanian weather phenomena to concise English labels for local summary.
PHENOMENA_MAP = [
    (r"intensificări\s+(puternice\s+)?ale\s+vântului|vânt\s+puternic|vânt(ul|ului)?\b", "Strong wind"),
    (r"viscol", "Blizzard"),
    (r"ninsori|ninge|zăpadă|ninsoare", "Snow"),
    (r"precipitații\s+(slabe\s+)?mixte", "Mixed precip."),
    (r"ploi\s+torențiale|precipitații\s+abundente|cantități\s+de\s+apă", "Heavy rain"),
    (r"ploaie|ploi|ploua|precipitații", "Rain"),
    (r"furtuni|furtună|vijelii|vijelie", "Storms"),
    (r"descărcări\s+electrice", "Thunderstorms"),
    (r"grindină", "Hail"),
    (
        r"caniculă|canicul|val\s+de\s+căldură|temperaturi\s+ridicate"
        r"|temperaturi\s+extreme|nopți\s+tropicale|nopti\s+tropicale"
        r"|disconfort\s+termic|cald\b",
        "Extreme heat",
    ),
    (r"ger\b|temperaturi\s+scăzute|rece\b|frig\b", "Cold"),
    (r"brumă|îngheț", "Frost"),
    (r"ceață", "Fog"),
    (r"polei", "Ice"),
]

MONTH_NUM = {
    "ianuarie": "1", "februarie": "2", "martie": "3",
    "aprilie": "4", "mai": "5", "iunie": "6",
    "iulie": "7", "august": "8", "septembrie": "9",
    "octombrie": "10", "noiembrie": "11", "decembrie": "12",
}

COLOR_EMOJI = {
    "GALBEN": "🟡",
    "PORTOCALIU": "🟠",
    "ROSU": "🔴",
    "NECUNOSCUT": "⚪",
}

COLOR_RGB = {
    "GALBEN":     {"r": 255, "g": 200, "b": 0},
    "PORTOCALIU": {"r": 255, "g": 120, "b": 0},
    "ROSU":       {"r": 255, "g": 0,   "b": 0},
    "NECUNOSCUT": {"r": 200, "g": 200, "b": 200},
}

# ANM's feed carries the authoritative per-county severity directly: each
# ``<avertizare>`` has ``<judet cod="XX" culoare="N"/>`` children where
# ``culoare`` is 0 (none), 1 (galben), 2 (portocaliu) or 3 (roșu). That is
# exact - unlike the prose keyword filter which over-includes broad
# macro-regions. See COUNTY_CODE / COD_COLOR.
COD_COLOR = {1: "GALBEN", 2: "PORTOCALIU", 3: "ROSU"}

# County name -> the 2-letter ``cod`` used in the feed's ``<judet>`` elements.
# Names are byte-identical to COUNTY_KEYWORDS keys.
COUNTY_CODE: dict[str, str] = {
    "Alba": "AB",
    "Arad": "AR",
    "Argeș": "AG",
    "Bacău": "BC",
    "Bihor": "BH",
    "Bistrița-Năsăud": "BN",
    "Botoșani": "BT",
    "Brașov": "BV",
    "Brăila": "BR",
    "București": "B",
    "Buzău": "BZ",
    "Călărași": "CL",
    "Caraș-Severin": "CS",
    "Cluj": "CJ",
    "Constanța": "CT",
    "Covasna": "CV",
    "Dâmbovița": "DB",
    "Dolj": "DJ",
    "Galați": "GL",
    "Giurgiu": "GR",
    "Gorj": "GJ",
    "Harghita": "HR",
    "Hunedoara": "HD",
    "Ialomița": "IL",
    "Iași": "IS",
    "Ilfov": "IF",
    "Maramureș": "MM",
    "Mehedinți": "MH",
    "Mureș": "MS",
    "Neamț": "NT",
    "Olt": "OT",
    "Prahova": "PH",
    "Sălaj": "SJ",
    "Satu Mare": "SM",
    "Sibiu": "SB",
    "Suceava": "SV",
    "Teleorman": "TR",
    "Timiș": "TM",
    "Tulcea": "TL",
    "Vâlcea": "VL",
    "Vaslui": "VS",
    "Vrancea": "VN",
}
