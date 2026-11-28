import os
from urllib.parse import urljoin, urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, HttpUrl
from recipe_scrapers import scrape_html
from recipe_scrapers._exceptions import (
    NoSchemaFoundInWildMode,
    WebsiteNotImplementedError,
)

from matching import (
    DAIRY_TAILS,
    GLUTEN_FREE_PREFIXES,
    PLANT_PREFIXES,
    compile_mapping,
    find_trigger,
    is_equipment,
)
from quantities import parse_ingredient
from rate_limit import RateLimiter
from ratios import alternative_amount
from safe_fetch import FetchError, fetch_html

SCRAPINGBEE_API_KEY = os.getenv("SCRAPINGBEE_API_KEY")


app = FastAPI(title="Smart Recipe Substitute API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:3000",
        "https://swapchef.nl",
        "https://www.swapchef.nl",
        "capacitor://localhost",
        "https://localhost",
        "http://localhost",
    ],
    allow_methods=["POST"],
    allow_headers=["*"],
)

# ── Gedeelde lijsten ─────────────────────────────────────────────────────────
# Zuivel en ei gelden voor de allergie én voor vegan; daarom staan ze hier één keer.

_ZUIVEL = [
    "roomboter bladerdeeg", "boter bladerdeeg",
    "roomboter", "karnemelk", "slagroom", "crème fraîche", "creme fraiche",
    "mascarpone", "mozzarella", "parmezaan", "parmesan", "parmigiano", "pecorino",
    "grana padano", "ricotta", "roomkaas", "burrata",
    "brie", "camembert", "gorgonzola", "feta", "cheddar",
    "gouda", "edam", "gruyère", "gruyere", "emmentaler", "manchego",
    "halloumi", "paneer", "cottage cheese", "hüttenkäse", "huttenkase",
    "taleggio", "fontina", "provolone", "stilton", "roquefort", "raclette", "comté",
    "skyr", "kefir", "wei", "weipoeder", "bechamel", "béchamel",
    "witte chocolade", "melkchocolade",
    "melk", "room", "boter", "kaas", "kwark", "yoghurt",
    "ghee", "vla", "pudding", "custard", "ijs",
    "hangop", "labneh", "tzatziki", "raita", "dulce de leche", "boursin",
    "zuivelspread",
    # Pesto uit een pot bevat bijna altijd kaas.
    "pesto", "groene pesto", "rode pesto", "pestosaus",
]
# Samenstellingen die hierop eindigen zijn ook zuivel: geitenkaas, kookroom, kruidenboter.
_ZUIVEL_HEADS = ["kaas", "melk", "room", "boter", "yoghurt", "kwark", "vla"]
# ... behalve deze: geen zuivel, of geen eten.
_ZUIVEL_HEAD_EXCEPTIONS = ["leverkaas", "hoofdkaas", "stroom", "droom", "aroom"]

_EI = [
    "ei", "eieren", "eitje", "eitjes", "eigeel", "eiwit", "eidooier", "eierdooier",
    "kippenei", "scharrelei", "kwartelei", "omelet", "advocaat",
    "mayonaise", "mayo", "hollandaisesaus", "bearnaisesaus", "aioli", "meringue",
    "custard", "lemon curd",
    "hollandaise", "bearnaise", "béarnaise", "aïoli",
    # Sauzen op basis van mayonaise
    "tartaarsaus", "remoulade", "ravigotte", "fritessaus", "cocktailsaus",
    # Gebak en deeg waar ei in hoort
    "schuimpjes", "schuimgebak", "macaron", "macarons", "lange vingers",
    "banketbakkersroom", "crème pâtissière", "brioche", "verse pasta",
]
_EI_HEADS = ["eieren", "eitjes", "eidooier", "eidooiers"]

# Samenstellingen die hierop eindigen zijn vlees: stooflappen, duivenborst, kalfsworst,
# ontbijtspek, beenham, scharrelkip, kipgehakt, varkenshaas.
_VLEES_HEADS = ["vlees", "worst", "lappen", "lapjes", "borst",
                "spek", "ham", "kip", "gehakt", "filet", "haas"]
# ... behalve deze.
_VLEES_HEAD_EXCEPTIONS = ["boterham", "graham", "paashaas"]
# "gehakt" als bereidingswijze (fijnsnijden), niet als vleessoort
_GEHAKT_BEREIDING = ["grof gehakt", "fijn gehakt", "fijngehakt", "middelfijn gehakt",
                     "grofgehakt", "kleingehakt", "versgehakt", "gehakte"]

# Graanproducten van tarwe, rogge, gerst of spelt. Ze tellen voor gluten, en ook voor
# FODMAP (fructanen) en voor de diëten zonder granen.
_GLUTENGRAAN = [
    "bloem", "tarwe", "pasta", "couscous", "paneermeel", "brood",
    "broodkruimels", "crackers", "rogge", "gerst", "spelt",
    "bulgur", "semolina", "meel", "macaroni", "spaghetti",
    "tagliatelle", "fettuccine", "penne", "rigatoni", "fusilli",
    "linguine", "farfalle", "lasagne", "lasagnebladen", "orzo",
    "vermicelli", "capellini", "tortellini", "ravioli",
    "cannelloni", "pappardelle", "conchiglie", "orecchiette", "spirelli",
    "stokbrood", "baguette", "ciabatta", "focaccia", "pistolet",
    "bagel", "broodje", "beschuit", "knäckebröd", "pitabrood",
    "pita", "naan", "chapati", "wrap", "croissant", "toast",
    "boterham", "roggebrood", "pannenkoek", "wafel", "biscuit",
    "koekje", "koekjes", "cake", "gebak", "muffin",
    "gnocchi", "dumpling", "gyoza",
    "panko", "tortilla", "griesmeel", "gort", "parelgort",
    "croutons", "crouton",
    "noedels", "mie", "bami", "udon", "ramen", "soba", "speculaas",
    "koek", "ontbijtkoek", "bladerdeeg", "filodeeg", "pizzadeeg",
    "bakmeel", "tarwebloem",
    "volkoren", "durum", "kamut", "khorasan", "einkorn", "emmer", "triticale",
    "freekeh", "farro", "zemelen",
    "loempiavel", "loempiavellen", "wontonvel", "wontonvellen",
    "taartbodem", "pizzabodem", "pizza", "lange vingers", "tempura",
    "matse", "matses", "matze", "bitterbal", "bitterballen", "kroket", "kroketten",
    "poffertjes",
]
# Samenstellingen die hierop eindigen zijn ook graan: patentbloem, pitabrood, stroopwafels.
_GRAAN_HEADS = ["bloem", "meel", "brood", "broodje", "broodjes", "deeg", "noedels",
                "koek", "koekje", "koekjes", "wafel", "wafels"]
# Eerste delen die van brood, deeg, koek of wafel iets zonder tarwe maken. Korter dan de
# lijst voor meel: sesambrood en bananenbrood zijn gewoon van tarwe.
_GRAANVRIJ_BROOD = ("rijst", "mais", "maïs", "boekweit", "glutenvrij", "amandel",
                    "kokos", "teff", "quinoa", "gierst", "cassave", "kikkererwt",
                    "linzen", "lijnzaadcracker")
_GRAANVRIJ_NOEDELS = ("rijst", "glas", "konjac", "courgette", "zoete", "kelp", "mungboon")
_BROOD_HEADS = ("brood", "broodje", "broodjes", "deeg", "koek", "koekje", "koekjes",
                "wafel", "wafels")
_GRAAN_HEAD_SKIP = {
    **{head: _GRAANVRIJ_BROOD for head in _BROOD_HEADS},
    "noedels": _GRAANVRIJ_NOEDELS,
}
# Voor diëten zonder granen telt ook rijstbrood en maïswafel.
_GRAAN_HEAD_ALLES = {head: () for head in _BROOD_HEADS}

# Bonen die als groente of als iets heel anders tellen: sperziebonen, koffiebonen.
_GEEN_PEULVRUCHT = ("sperzie", "snij", "prinsesse", "haricot", "cacao", "koffie",
                    "vanille", "tonka", "was")

_SCHAALDIEREN = [
    "garnaal", "garnalen", "garnaaltje", "garnaaltjes", "kreeft", "krab",
    "langoustine", "scampi", "rivierkreeft", "noordzee garnaal",
    "gamba", "gamba's", "gambas", "crevetten", "homard", "zeekreeft",
    "koningskrab", "spinkrab", "sneeuwkrab", "prawn", "prawns", "shrimp", "shrimps",
    "lobster", "bisque",
    # Gemaakt van garnalen
    "kroepoek", "trassi", "terasi", "belacan",
    "zeevruchten", "fruits de mer", "seafood",
]
_SCHAALDIER_HEADS = ["garnaal", "garnalen", "kreeft", "krab"]

_WEEKDIEREN = [
    "inktvis", "pijlinktvis", "octopus", "mossel", "mosselen",
    "oester", "oesters", "sint-jakobsschelp", "jakobsschelp", "coquille",
    "wulk", "alikruik", "slak", "abalone", "venusschelp", "tapijtschelp",
    "calamari", "calamares", "kokkel", "kokkels", "vongole", "clam", "clams",
    "escargot", "escargots", "sepia", "zeekat", "squid", "zeeslak",
    "mesheft", "mesheften", "scheermessen",
    "zeevruchten", "fruits de mer", "seafood",
]

_VARKEN = [
    "varken", "varkensvlees", "varkenshaas", "varkensbuik", "buikspek",
    "spek", "speklap", "ham", "bacon", "pancetta", "prosciutto", "lardo",
    "guanciale", "mortadella", "coppa", "cervelaat",
    "worst", "braadworst", "rookworst", "metworst", "knakworst",
    "chorizo", "salami", "leverworst", "bloedworst", "frankfurter", "saucijs",
    "karbonade", "schouderkarbonade", "ribkarbonade", "kotelet",
    "spareribs", "sparerib", "krabbetjes", "pulled pork", "procureur",
    "casselerrib", "kassler",
    "varkensschouder", "varkensnek", "slavink", "halfom", "half-om-half",
    "reuzel", "zult",
]
# ontbijtspek, beenham, parmaham
_VARKEN_HEADS = ["spek", "ham"]
# kalkoenham, kippenspek en runderspek zijn geen varken.
_GEEN_VARKEN = ("kip", "kippen", "kalkoen", "rund", "runder", "lams", "kalfs",
                "vega", "vegan", "soja", "tofu")

_ALCOHOL = [
    "alcohol", "wijn", "bier", "rum", "cognac", "whisky", "whiskey", "bourbon",
    "jenever", "port", "sherry", "marsala",
    "mirin", "sake", "likeur", "amaretto", "wodka", "vodka", "gin",
    "brandy", "calvados", "vermout", "prosecco", "champagne", "cava",
    "cider", "kirsch", "limoncello", "tequila", "madeira", "armagnac", "grappa",
    "ouzo", "pernod", "pastis", "sambuca", "cointreau", "grand marnier",
    "triple sec", "kahlua", "baileys", "campari", "aperol", "roséwijn",
    "wijnazijn",
]
# rijstwijn, kookwijn, witbier, sinaasappellikeur
_ALCOHOL_HEADS = ["wijn", "likeur", "bier"]

_SUIKER = [
    "suiker", "basterdsuiker", "poedersuiker", "rietsuiker",
    "bruine suiker", "kristalsuiker", "kandijsuiker",
    "kokosbloesemsuiker", "palmsuiker", "druivensuiker",
    "honing", "ahornsiroop", "agave", "agavesiroop",
    "glucosestroop", "fructosestroop", "maltosestroop", "glucosesiroop",
    "invertsuiker", "melasse", "golden syrup", "stroop", "siroop",
]
# vanillesuiker, dadelstroop, limonadesiroop
_SUIKER_HEADS = ["suiker", "stroop", "siroop"]

# Granen en zetmeel zonder gluten; niet voor keto, paleo of Whole30.
_GRAAN_OVERIG = [
    "rijst", "basmatirijst", "zilvervliesrijst", "mais", "maïs", "maizena",
    "maïzena", "polenta", "quinoa", "haver", "havermout", "muesli", "granola",
    "cruesli", "cornflakes", "gierst", "teff", "boekweit", "bier",
    "rijstmeel", "rijstbloem", "rijstnoedels", "rijstpapier", "maismeel", "maïsmeel",
]
_PEULVRUCHTEN = ["bonen", "linzen", "kikkererwten", "kidneybonen", "kapucijners",
                 "peulvruchten"]


# ── Allergen mapping ─────────────────────────────────────────────────────────

ALLERGEN_MAP = {
    "lactose": {
        "triggers": _ZUIVEL,
        "heads": _ZUIVEL_HEADS,
        "head_exceptions": _ZUIVEL_HEAD_EXCEPTIONS,
        "compound_skip": PLANT_PREFIXES,
        "alt": "Plantaardig zuivelalternatief (soja, haver of kokos)",
        "alt_map": {
            "melk":          "Ongezoete havermelk of sojamelk of rijstmelk",
            "room":          "Kokosroom of haverroom",
            "slagroom":           "Kokosslagroom of plantaardige slagroom",
            "boter":              "Plantaardige boter of kokosolie",
            "roomboter":          "Plantaardige boter of kokosolie",
            "roomboter bladerdeeg": "Lactosevrij bladerdeeg of plantaardig bladerdeeg",
            "boter bladerdeeg":   "Lactosevrij bladerdeeg of plantaardig bladerdeeg",
            "ghee":               "Kokosolie of plantaardige boter",
            "yoghurt":       "Kokosyoghurt of sojamelkyoghurt",
            "kwark":         "Sojakwark of kokos-kwark",
            "mascarpone":    "Cashew-mascarpone of soja-mascarpone",
            "ricotta":       "Tofu-ricotta of vegane ricotta",
            "crème fraîche": "Plantaardige crème fraîche (op basis van kokos of soja)",
            "creme fraiche": "Plantaardige crème fraîche (op basis van kokos of soja)",
            "mozzarella":    "Vegane mozzarella op basis van cashewnoten en rijst",
            "parmezaan":     "Edelgistvlokken of vegane parmezaan",
            "parmesan":      "Edelgistvlokken of vegane parmezaan",
            "pecorino":      "Edelgistvlokken of vegane harde kaas",
            "feta":          "Tofu-feta (tofu met citroensap en zout) of vegane feta",
            "brie":          "Vegane zachte kaas of cashewkaas",
            "camembert":     "Vegane zachte kaas of cashewkaas",
            "gorgonzola":    "Vegane blauwe kaas",
            "cheddar":       "Vegane harde kaas of voedingsgist",
            "gouda":         "Vegane harde kaas of voedingsgist",
            "edam":          "Vegane harde kaas of voedingsgist",
            "gruyère":       "Vegane harde kaas of voedingsgist",
            "gruyere":       "Vegane harde kaas of voedingsgist",
            "emmentaler":    "Vegane harde kaas of voedingsgist",
            "burrata":       "Vegane burrata of cashew-burrata",
            "karnemelk":     "Sojamelk met een scheutje citroensap of azijn",
            "vla":           "Sojavla of havervla",
            "pudding":       "Sojapudding of kokospudding",
            "custard":       "Sojacustard of kokoscustard",
            "ijs":           "Kokosijs of sojaijs",
            "kaas":          "Vegane kaas of voedingsgist",
            "roomkaas":      "Vegan spread op basis van amandel of soja",
            "pesto":         "Zelfgemaakt van basilicum, olie, pijnboompitten en edelgistvlokken",
            "groene pesto":  "Zelfgemaakt van basilicum, olie, pijnboompitten en edelgistvlokken",
            "rode pesto":    "Zelfgemaakt van basilicum, olie, pijnboompitten en edelgistvlokken",
            "pestosaus":     "Zelfgemaakt van basilicum, olie, pijnboompitten en edelgistvlokken",
            "tzatziki":      "Kokosyoghurt met komkommer, dille en citroensap",
            "raita":         "Kokosyoghurt met komkommer en munt",
            "boursin":       "Plantaardige kruidenroomkaas",
        },
        "exceptions": ["kokosmelk", "amandelmelk", "havermelk", "sojamelk",
                       "rijstmelk", "kokosroom", "kokosboter", "lactosevrij",
                       "lactosevrije"],
    },
    "gluten": {
        "triggers": _GLUTENGRAAN + [
            "haver", "havermout", "muesli", "granola", "cruesli", "bier", "seitan",
            "mout", "moutextract",
            # Sauzen op basis van sojasaus (met tarwe)
            "sojasaus", "ketjap", "kecap", "hoisin", "hoisinsaus", "teriyaki",
        ],
        "heads": _GRAAN_HEADS,
        "head_exceptions": ["zetmeel"],
        "compound_skip": GLUTEN_FREE_PREFIXES,
        "head_skip": _GRAAN_HEAD_SKIP,
        "alt": "Glutenvrije variant (boekweit/rijst)",
        "alt_map": {
            "sojasaus":        "Glutenvrije tamari of kokos aminos (controleer etiket)",
            "ketjap":          "Glutenvrije ketjap of kokos aminos (controleer etiket)",
            "kecap":           "Glutenvrije ketjap of kokos aminos (controleer etiket)",
            "noedels":         "Rijstnoedels of glasnoedels",
            "mie":             "Rijstnoedels of glasnoedels",
            "bami":            "Rijstnoedels of glasnoedels",
            "udon":            "Rijstnoedels of glasnoedels",
            "ramen":           "Rijstnoedels of glasnoedels",
            "haver":           "Glutenvrije haver (controleer etiket)",
            "havermout":       "Glutenvrije havermout (controleer etiket)",
            "panko":           "Glutenvrij paneermeel of fijngemalen maïsvlokken",
            "pasta":           "Glutenvrije maïs- of bruine rijstpasta",
            "spaghetti":       "Glutenvrije spaghetti van maïs of rijst",
            "macaroni":        "Glutenvrije macaroni van maïs of rijst",
            "penne":           "Glutenvrije penne van maïs of rijst",
            "rigatoni":        "Glutenvrije rigatoni of Palmini (harten van palm)",
            "fusilli":         "Glutenvrije fusilli van maïs of rijst",
            "tagliatelle":     "Glutenvrije tagliatelle van rijst of boekweit",
            "fettuccine":      "Glutenvrije fettuccine van rijst",
            "lasagne":         "Glutenvrije lasagnebladen van maïs of rijst",
            "lasagnebladen":   "Glutenvrije lasagnebladen van maïs of rijst",
            "gebakken uitjes": "Glutenvrije gebakken uitjes (gefrituurd in rijstmeel, te vinden bij de toko)",
            "hoisin":          "Glutenvrije hoisinsaus (lees het etiket)",
            "hoisinsaus":      "Glutenvrije hoisinsaus (lees het etiket)",
            "teriyaki":        "Glutenvrije teriyakisaus of tamari met een beetje suiker (lees het etiket)",
            "paneermeel":      "Glutenvrij paneermeel of fijngemalen maïsvlokken",
            "bier":            "Glutenvrij bier (lees het etiket)",
            "couscous":        "Quinoa of maïscouscous",
            "bulgur":          "Quinoa of boekweit",
        },
        "exceptions": ["maïsbloem", "rijstbloem", "boekweitbloem", "glutenvrij",
                       "glutenvrije"],
    },
    "noten": {
        "triggers": ["pinda", "cashew", "walnoot", "amandel", "hazelnoot",
                     "pistache", "pecan", "macadamia", "notenboter", "pindasaus",
                     "pindakaas", "notenpasta", "paranoot", "amandelspijs",
                     "marsepein", "praline", "praliné", "nougat",
                     "noten", "nootjes", "walnoten", "hazelnoten", "paranoten",
                     "saté", "sate", "sateh", "satésaus", "satesaus", "arachide",
                     "studentenhaver", "pesto", "nutella", "gianduja",
                     "frangipane", "amaretti",
                     "spijs", "banketspijs", "noga", "chocoladepasta", "chocopasta",
                     "bitterkoekje", "bitterkoekjes", "baklava", "macaron", "macarons",
                     "gado gado", "gadogado"],
        # walnoten, cashewnoten, een handje paranoten
        "heads": ["noot", "noten", "nootjes"],
        "compound_skip": ("kokos", "muskaat", "tijger"),
        "alt": "Zonnebloem- of pompoenpitten",
        "alt_map": {
            "pesto":        "Notenvrije pesto, bijvoorbeeld met zonnebloempitten (controleer etiket)",
            "saté":         "Saus op basis van zonnebloempasta met kokosmelk en gember",
            "sate":         "Saus op basis van zonnebloempasta met kokosmelk en gember",
            "sateh":        "Saus op basis van zonnebloempasta met kokosmelk en gember",
            "satésaus":     "Saus op basis van zonnebloempasta met kokosmelk en gember",
            "satesaus":     "Saus op basis van zonnebloempasta met kokosmelk en gember",
            "nutella":      "Notenvrij chocoladebeleg (controleer etiket)",
            "praliné":      "Gekarameliseerde zonnebloempitten of pompoenpitten",
            "pindakaas":    "Zonnebloempittenpasta of erwtenboter",
            "pindasaus":    "Saus op basis van zonnebloempasta met kokosmelk en gember",
            "notenboter":   "Zonnebloempittenpasta of pompoenpittpasta",
            "notenpasta":   "Zonnebloempittenpasta of pompoenpittpasta",
            "amandelspijs": "Zonnebloemspijs of kokosspijs",
            "marsepein":    "Kokosspijs of zonnebloemspijs als marsepein-alternatief",
            "praline":      "Gekarameliseerde zonnebloempitten of pompoenpitten",
            "nougat":       "Notenvrije nougat op basis van zaden (controleer etiket)",
            "noga":         "Notenvrije noga op basis van zaden (controleer etiket)",
            "spijs":        "Zonnebloemspijs of kokosspijs",
            "banketspijs":  "Zonnebloemspijs of kokosspijs",
            "chocoladepasta": "Notenvrij chocoladebeleg (controleer etiket)",
            "chocopasta":   "Notenvrij chocoladebeleg (controleer etiket)",
            "bitterkoekje": "Koekjes zonder noten (controleer etiket)",
            "bitterkoekjes": "Koekjes zonder noten (controleer etiket)",
            "amaretti":     "Koekjes zonder noten (controleer etiket)",
            "macaron":      "Schuimpjes zonder amandel (controleer etiket)",
            "macarons":     "Schuimpjes zonder amandel (controleer etiket)",
            "baklava":      "Gebak zonder noten (controleer etiket)",
            "gado gado":    "Saus op basis van zonnebloempasta met kokosmelk en gember",
            "gadogado":     "Saus op basis van zonnebloempasta met kokosmelk en gember",
        },
        "exceptions": ["nootmuskaat"],
    },
    "ei": {
        "triggers": _EI,
        "heads": _EI_HEADS,
        "alt": "Lijnzaad-ei (1 el lijnzaad + 3 el water) of aquafaba",
        "alt_map": {
            "ei":             "Lijnzaad-ei (1 el gebroken lijnzaad + 3 el water, 5 min. laten staan) of aquafaba (3 el per stuk)",
            "eieren":         "Lijnzaad-ei per stuk (1 el lijnzaad + 3 el water) of appelmoes (60 g per stuk) of aquafaba",
            "eigeel":         "Aquafaba of 1 el plantaardige olie voor rijkheid en binding",
            "eiwit":          "Aquafaba (opgeklopt) voor volume of binding",
            "mayonaise":      "Vegane mayonaise",
            "mayo":           "Vegane mayonaise",
            "aioli":          "Knoflookcrème op basis van cashew of olijfolie met knoflookpoeder",
            "hollandaisesaus":"Plantaardige hollandaise op basis van cashew of sojaroom",
            "bearnaisesaus":  "Plantaardige bearnaise op basis van cashew met dragon",
            "meringue":       "Aquafaba-meringue (klop 150ml kikkererwtenvloeistof stijf)",
            "custard":        "Sojacustard of kokoscustard",
            "lemon curd":     "Plantaardige lemon curd op basis van kokosmelk en maïzena",
            "hollandaise":    "Plantaardige hollandaise op basis van cashew of sojaroom",
            "bearnaise":      "Plantaardige bearnaise op basis van cashew met dragon",
            "béarnaise":      "Plantaardige bearnaise op basis van cashew met dragon",
            "aïoli":          "Knoflookcrème op basis van cashew of olijfolie met knoflookpoeder",
            "tartaarsaus":    "Saus op basis van vegane mayonaise (lees het etiket)",
            "remoulade":      "Saus op basis van vegane mayonaise (lees het etiket)",
            "ravigotte":      "Saus op basis van vegane mayonaise (lees het etiket)",
            "fritessaus":     "Vegane fritessaus of vegane mayonaise (lees het etiket)",
            "cocktailsaus":   "Saus op basis van vegane mayonaise (lees het etiket)",
            "schuimpjes":     "Stijfgeklopte aquafaba met suiker, gedroogd in de oven",
            "schuimgebak":    "Stijfgeklopte aquafaba met suiker, gedroogd in de oven",
            "macaron":        "Variant op basis van aquafaba",
            "macarons":       "Variant op basis van aquafaba",
            "lange vingers":  "Eivrije koekjes (lees het etiket)",
            "brioche":        "Brood zonder ei (lees het etiket)",
            "verse pasta":    "Gedroogde pasta zonder ei (lees het etiket)",
            "banketbakkersroom": "Plantaardige banketbakkersroom met maïzena",
            "crème pâtissière":  "Plantaardige banketbakkersroom met maïzena",
            "omelet":         "Beslag van kikkererwtenmeel en water, gebakken in de pan",
            "advocaat":       "Plantaardige vla met een scheutje rum-aroma",
        },
        "exceptions": ["eikenblad", "wei-eiwit", "wei eiwit", "plantaardig eiwit"],
    },
    "soja": {
        "triggers": ["soja", "tofu", "tofoe", "tahoe", "tempeh", "tempé", "natto", "miso", "tamari", "edamame", "kecap",
                     "sojamelk", "sojaroom", "sojasaus", "ketjap", "shoyu",
                     "teriyaki", "yakitori", "hoisin", "hoisinsaus",
                     "zwarte bonensaus", "gochujang", "doenjang", "ponzu", "yuba"],
        "alt": "Kokos aminos (in sauzen) of kikkererwten (in gerechten)",
        "alt_map": {
            "sojamelk":  "Havermelk of rijstmelk",
            "sojaroom":  "Haverroom of kokosroom",
            "sojasaus":  "Kokos aminos",
            "ketjap":    "Kokos aminos als sojavrije ketjap-basis",
            "tofu":      "Stevige blokjes bloemkool of kikkererwten",
            "tempeh":    "Gebakken kikkererwten of gedroogde linzen",
        },
        "exceptions": [],
    },
    "schaaldieren": {
        "triggers": _SCHAALDIEREN,
        # noordzeekrab, tijgergarnalen
        "heads": _SCHAALDIER_HEADS,
        "alt": "Hartjes van palm of bloemkoolroosjes voor textuur",
        "alt_map": {
            "garnaal":        "Hartjes van palm of konjac-garnalen voor vergelijkbare textuur",
            "garnaaltje":     "Hartjes van palm of konjac-garnalen voor vergelijkbare textuur",
            "garnaaltjes":    "Hartjes van palm of konjac-garnalen voor vergelijkbare textuur",
            "kroepoek":       "Cassavechips of groentechips zonder garnalen (lees het etiket)",
            "trassi":         "Miso of een scheutje sojasaus voor hartige diepte",
            "terasi":         "Miso of een scheutje sojasaus voor hartige diepte",
            "belacan":        "Miso of een scheutje sojasaus voor hartige diepte",
            "garnalen":       "Hartjes van palm of konjac-garnalen voor vergelijkbare textuur",
            "gamba":          "Hartjes van palm of konjac-garnalen voor vergelijkbare textuur",
            "gamba's":        "Hartjes van palm of konjac-garnalen voor vergelijkbare textuur",
            "gambas":         "Hartjes van palm of konjac-garnalen voor vergelijkbare textuur",
            "scampi":         "Hartjes van palm of konjac-garnalen voor vergelijkbare textuur",
            "kreeft":         "Hartjes van palm of stevige champignons (gegrild)",
            "homard":         "Hartjes van palm of stevige champignons (gegrild)",
            "zeekreeft":      "Hartjes van palm of stevige champignons (gegrild)",
            "krab":           "Hartjes van palm of artisjokharten voor vergelijkbare smaak",
            "koningskrab":    "Hartjes van palm of artisjokharten voor vergelijkbare smaak",
            "langoustine":    "Hartjes van palm of bloemkoolroosjes (gebakken in boter)",
        },
        "exceptions": [],
    },
    "paprika": {
        "triggers": ["paprika", "paprikapoeder", "paprikapasta", "paprikasaus",
                     "rode paprika", "groene paprika", "gele paprika", "oranje paprika",
                     "chilipoeder", "cayennepeper", "chilivlokken", "harissa",
                     "sriracha", "sambal", "piment", "peperoni",
                     # Pepers zijn familie van de paprika
                     "chili", "chilli", "cayenne", "rode peper", "rode pepers",
                     "groene peper", "groene pepers", "spaanse peper", "spaanse pepers",
                     "jalapeño", "jalapeno", "chipotle", "tabasco", "ajvar",
                     "gochujang", "pimentón", "pimenton", "lombok", "rawit",
                     "peperoncino", "madame jeanette", "adjuma", "chorizo",
                     "piri piri", "peri peri",
                     "tacokruiden", "fajitakruiden", "burritokruiden", "cajunkruiden"],
        # puntpaprika, snackpaprika
        "heads": ["paprika"],
        "alt": "Courgette of wortel (voor vulling), kurkuma (voor kleur/poeder)",
        "alt_map": {
            "paprika":        "Courgette of wortel (vergelijkbare bite en vulling zonder capsaïcine)",
            "rode paprika":   "Courgette of wortel (qua vulling) of rode biet voor kleur",
            "groene paprika": "Courgette of bleekselderij voor vergelijkbare frisheid",
            "gele paprika":   "Courgette of gele courgette voor kleur en mildheid",
            "oranje paprika": "Wortel (geraspte of fijngesneden) voor vergelijkbare zoetheid",
            "paprikapoeder":  "Kurkuma en komijn voor kleur en aardse smaak (zonder capsaïcine)",
            "chilipoeder":    "Kurkuma en zwarte peper voor warmte zonder scherpte",
            "cayennepeper":   "Zwarte peper of gemberpoeder als milde pikante vervanging",
            "harissa":        "Geroosterde tomatenpuree met komijn en koriander (zonder peper)",
            "sambal":         "Gembergarnituur of mierikswortelsaus voor scherpte zonder capsaïcine",
            "chili":          "Zwarte peper of gember voor scherpte zonder capsaïcine",
            "chilli":         "Zwarte peper of gember voor scherpte zonder capsaïcine",
            "cayenne":        "Zwarte peper of gemberpoeder als milde pikante vervanging",
            "rode peper":     "Zwarte peper of gember voor scherpte zonder capsaïcine",
            "rode pepers":    "Zwarte peper of gember voor scherpte zonder capsaïcine",
            "groene peper":   "Zwarte peper of gember voor scherpte zonder capsaïcine",
            "groene pepers":  "Zwarte peper of gember voor scherpte zonder capsaïcine",
            "spaanse peper":  "Zwarte peper of gember voor scherpte zonder capsaïcine",
            "spaanse pepers": "Zwarte peper of gember voor scherpte zonder capsaïcine",
            "jalapeño":       "Zwarte peper of gember voor scherpte zonder capsaïcine",
            "jalapeno":       "Zwarte peper of gember voor scherpte zonder capsaïcine",
            "lombok":         "Zwarte peper of gember voor scherpte zonder capsaïcine",
            "rawit":          "Zwarte peper of gember voor scherpte zonder capsaïcine",
            "madame jeanette": "Zwarte peper of gember voor scherpte zonder capsaïcine",
            "adjuma":         "Zwarte peper of gember voor scherpte zonder capsaïcine",
            "peperoncino":    "Zwarte peper of gember voor scherpte zonder capsaïcine",
            "chipotle":       "Gerookt zout met zwarte peper",
            "tabasco":        "Mierikswortelsaus of een paar druppels citroensap met zwarte peper",
            "sriracha":       "Mierikswortelsaus of gember met knoflook",
            "ajvar":          "Geroosterde auberginepuree",
            "gochujang":      "Miso met een beetje gember",
            "pimentón":       "Kurkuma en komijn, met gerookt zout voor de rooksmaak",
            "pimenton":       "Kurkuma en komijn, met gerookt zout voor de rooksmaak",
            "chorizo":        "Worst zonder paprika, bijvoorbeeld verse saucijs met komijn en knoflook",
            "tacokruiden":    "Komijn, koriander en oregano",
            "fajitakruiden":  "Komijn, koriander en oregano",
            "burritokruiden": "Komijn, koriander en oregano",
            "cajunkruiden":   "Tijm, oregano, knoflookpoeder en zwarte peper",
        },
        "exceptions": [],
    },
    "ui": {
        "triggers": ["ui", "uien", "uitje", "uitjes", "sjalot", "sjalotten",
                     "bosui", "bosuitje", "lente-ui", "lenteui", "prei",
                     "rode ui", "witte ui", "gele ui", "zilverui",
                     "uienpoeder", "uienpasta",
                     "pesto", "groene pesto", "rode pesto", "pestosaus",
                     "ajuin", "soepgroente", "soepgroenten",
                     # Bouillon en fond uit een blokje, poeder of pot bevatten meestal ui.
                     "bouillon", "fond"],
        # kippenbouillon, groentebouillon, kalfsfond, runderbouillonblokje
        "heads": ["bouillon", "fond", "bouillonblokje", "bouillonblokjes", "bouillontablet", "bouillonpoeder"],
        "alt": "Venkel of bleekselderij (voor bite), bieslook (als topping)",
        "alt_map": {
            "ui":          "Fijngesneden venkel of bleekselderij (voor bite en zoetheid)",
            "uien":        "Fijngesneden venkel of bleekselderij (voor bite en zoetheid)",
            "uitje":       "Fijngesneden venkel of bleekselderij",
            "uitjes":      "Fijngesneden venkel of bleekselderij",
            "sjalot":      "Fijngesneden venkel of bleekselderij",
            "sjalotten":   "Fijngesneden venkel of bleekselderij",
            "prei":        "Venkelstengels of courgettereepjes",
            "bosui":       "Bieslook (voor vergelijkbare milde smaak)",
            "bosuitje":    "Bieslook",
            "lente-ui":    "Bieslook",
            "lenteui":     "Bieslook",
            "rode ui":     "Fijngesneden venkel of bleekselderij (rode biet voor kleur in salades)",
            "witte ui":    "Fijngesneden venkel of bleekselderij",
            "gele ui":     "Fijngesneden venkel of bleekselderij",
            "zilverui":    "Kleine kappertjes of ingelegde venkel als zoet-zuur alternatief",
            "uienpoeder":  "Asafoetida (snufje) of bleekselderijpoeder",
            "uienpasta":   "Venkelpoeder of bleekselderijpasta",
            "pesto":       "Zelfgemaakt van alleen basilicum, olie en pijnboompitten",
            "groene pesto":"Zelfgemaakt van alleen basilicum, olie en pijnboompitten",
            "rode pesto":  "Zelfgemaakt van alleen zongedroogde tomaten, olie en pijnboompitten",
            "pestosaus":   "Zelfgemaakt van alleen basilicum, olie en pijnboompitten",
            "bouillon":    "Uivrije groentebouillon (lees het etiket) of zelfgetrokken zonder ui",
            "fond":        "Uivrije fond (lees het etiket) of zelfgetrokken zonder ui",
            "ajuin":       "Fijngesneden venkel of bleekselderij (voor bite en zoetheid)",
            "soepgroente": "Zelf gesneden wortel, knolselderij en peterselie",
            "soepgroenten": "Zelf gesneden wortel, knolselderij en peterselie",
        },
        "exceptions": ["bloemui", "knoflookui"],
    },
    "knoflook": {
        "triggers": ["knoflook", "knoflookteen", "knoflooktenen", "knoflookpoeder",
                     "knoflookpasta", "knoflookolie", "geperste knoflook",
                     "zwarte knoflook", "geroosterde knoflook", "knoflookgranulaat",
                     "aglio", "daslook",
                     # Hier zit bijna altijd knoflook in.
                     "aioli", "aïoli", "toum", "pesto", "groene pesto", "rode pesto",
                     "pestosaus", "tzatziki", "kruidenboter", "hummus", "hoemoes",
                     "houmous", "harissa", "sriracha", "chimichurri",
                     "currypasta", "kerriepasta"],
        "alt": "Asafoetida (snufje, geeft vergelijkbare diepte) of bieslook",
        "alt_map": {
            "knoflook":           "Mespuntje Asafoetida (duivelsdrek) of bieslook voor vergelijkbare diepte",
            "knoflookteen":       "Mespuntje Asafoetida of bieslook",
            "knoflooktenen":      "Mespuntje Asafoetida of bieslook",
            "knoflookpoeder":     "Mespuntje Asafoetida of bieslookpoeder",
            "geperste knoflook":  "Mespuntje Asafoetida of bieslook (fijngehakt)",
            "knoflookpasta":      "Asafoetida-pasta of bieslookpasta (knoflookvrij alternatief)",
            "knoflookolie":       "Bieslookolie of neutrale olie met een snufje Asafoetida",
            "zwarte knoflook":    "Donkere miso of balsamico-reductie (voor vergelijkbare zoet-umami diepte)",
            "geroosterde knoflook": "Geroosterde knolselderij met asafoetida voor vergelijkbare aardse zoetheid",
            "knoflookgranulaat":  "Asafoetida-poeder of bieslookpoeder (doseer voorzichtig)",
            "aglio":              "Mespuntje Asafoetida of bieslook als knoflookvrij alternatief",
            "daslook":            "Bieslook of het groen van bosui",
            "aioli":              "Mayonaise met citroensap en bieslook",
            "aïoli":              "Mayonaise met citroensap en bieslook",
            "toum":               "Mayonaise met citroensap en bieslook",
            "pesto":              "Zelfgemaakt van basilicum, olie, pijnboompitten en kaas",
            "groene pesto":       "Zelfgemaakt van basilicum, olie, pijnboompitten en kaas",
            "rode pesto":         "Zelfgemaakt van basilicum, olie, pijnboompitten en kaas",
            "pestosaus":          "Zelfgemaakt van basilicum, olie, pijnboompitten en kaas",
            "tzatziki":           "Yoghurt met komkommer, dille en citroensap",
            "kruidenboter":       "Boter met verse kruiden, zonder knoflook",
            "hummus":             "Zelfgemaakt van kikkererwten, tahin, citroen en komijn",
            "hoemoes":            "Zelfgemaakt van kikkererwten, tahin, citroen en komijn",
            "houmous":            "Zelfgemaakt van kikkererwten, tahin, citroen en komijn",
            "harissa":            "Variant zonder knoflook (lees het etiket) of zelfgemaakt",
            "sriracha":           "Variant zonder knoflook (lees het etiket) of sambal oelek",
            "chimichurri":        "Zelfgemaakt van peterselie, oregano, olie en azijn",
            "currypasta":         "Variant zonder knoflook (lees het etiket) of zelfgemaakt",
            "kerriepasta":        "Variant zonder knoflook (lees het etiket) of zelfgemaakt",
        },
        "exceptions": [],
    },
    # ── EU-allergenen (aanvullend op de 14 verplichte) ────────────────────────
    "vis": {
        "triggers": [
            # Zoetwatervis
            "forel", "zalm", "snoekbaars", "snoek", "baars", "karper",
            "paling", "aal", "spiering", "meerval", "brasem",
            # Zeevis
            "vis", "kabeljauw", "haring", "makreel", "tonijn", "sardine",
            "ansjovis", "tilapia", "pangasius", "bot", "zeetong", "schol",
            "heilbot", "tarbot", "zeebaars", "griet", "mul", "harder",
            "zeekarper", "zeebarbeel", "wijting", "schelvis", "pollak",
            "leng", "koolvis", "rog", "haai", "zwaardvis", "tongschar",
            "dorade", "zeebrasem", "roodbaars",
            # Gerookt/gezouten
            "gerookte zalm", "gerookte makreel", "gerookte haring",
            "bokking", "rollmops", "ansjovisfilet", "bottarga",
            # Vaak vergeten
            "tong", "poon", "sprot", "zeewolf", "zeeduivel", "kibbeling", "lekkerbek",
            "sardientje", "sardientjes", "maatjes", "wolfsbaars", "pilchard",
            "snapper", "lotte", "bacalao", "gravad lax", "gravlax",
            "tarama", "taramasalata", "caesardressing", "caesarsaus", "garum",
            "surimi", "kaviaar", "kuit", "dashi", "bonito", "bonitovlokken", "katsuobushi",
            "worcestersaus", "worcester",
            # Sauzen & pasta's met vis
            "vissaus", "worcestershiresaus", "anchovypasta", "anchovy",
        ],
        # stokvis, regenboogforel, snoekbaars; inktvis is een weekdier
        "heads": ["vis", "forel", "zalm", "baars", "haring", "makreel", "tonijn"],
        "compound_skip": ("inkt", "pijlinkt"),
        "alt": "Stevige tofu, kikkererwten of jackfruit",
        "alt_map": {
            "vissaus":             "Kokos aminos of tamari + een stukje zeewier voor umami",
            "worcestershiresaus":  "Veganistische worcestershiresaus of tamari",
            "ansjovis":            "Kappertjes of gedroogde tomaten voor vergelijkbare umami-diepte",
            "ansjovisfilet":       "Kappertjes of gedroogde tomaten voor vergelijkbare umami-diepte",
            "anchovypasta":        "Kappertjespasta of miso-pasta voor zoute diepte",
            "anchovy":             "Kappertjes of gedroogde tomaten voor vergelijkbare umami-diepte",
            "tonijn":              "Kikkererwten uit blik (vergelijkbare textuur en eiwitgehalte)",
            "zalm":                "Stevige tofu (gemarineerd) of wortelreepjes met rookaroma",
            "gerookte zalm":       "Gemarineerde wortelreepjes met rookaroma en dille",
            "gerookte makreel":    "Gerookte tofu of aubergine met rookaroma",
            "haring":              "Ingelegde augurk of bietjes voor vergelijkbare zure frisheid",
            "caesardressing":      "Dressing zonder ansjovis (lees het etiket)",
            "caesarsaus":          "Dressing zonder ansjovis (lees het etiket)",
            "worcestersaus":       "Veganistische worcestersaus of tamari",
            "worcester":           "Veganistische worcestersaus of tamari",
        },
        "exceptions": [],
    },
    "selderij": {
        "triggers": ["selderij", "bleekselderij", "knolselderij",
                     "selderijzaad", "selderijzout", "selderijpoeder",
                     "selderie", "bleekselderie", "knolselderie",
                     "soepgroente", "soepgroenten", "mirepoix", "soffritto",
                     # Bouillon en fond uit een blokje, poeder of pot bevatten meestal selderij.
                     "bouillon", "fond"],
        # bladselderij, groenselderij, groentebouillon, kalfsfond
        "heads": ["selderij", "selderie", "bouillon", "fond", "bouillonblokje", "bouillonblokjes", "bouillontablet", "bouillonpoeder"],
        "alt": "Venkel, courgette of pastinaak",
        "alt_map": {
            "bleekselderie":  "Venkelstengels of kohlrabi voor vergelijkbare crunch en frisheid",
            "knolselderie":   "Pastinaak of kohlrabi (vergelijkbare aardse smaak en textuur)",
            "bouillon":       "Selderijvrije bouillon (lees het etiket) of zelfgetrokken zonder selderij",
            "fond":           "Selderijvrije fond (lees het etiket) of zelfgetrokken zonder selderij",
            "soepgroente":    "Zelf gesneden wortel, prei en peterselie, zonder selderij",
            "soepgroenten":   "Zelf gesneden wortel, prei en peterselie, zonder selderij",
            "mirepoix":       "Zelf gesneden wortel en ui, met venkel in plaats van selderij",
            "soffritto":      "Zelf gesneden wortel en ui, met venkel in plaats van selderij",
            "bleekselderij":  "Venkelstengels of kohlrabi voor vergelijkbare crunch en frisheid",
            "knolselderij":   "Pastinaak of kohlrabi (vergelijkbare aardse smaak en textuur)",
            "selderijzaad":   "Venkelzaad of lavas (maggiplant)",
            "selderijzout":   "Venkelzout of lavas-poeder met zeezout",
            "selderijpoeder": "Venkelpoeder of gedroogde lavas",
        },
        "exceptions": [],
    },
    "mosterd": {
        "triggers": ["mosterd", "mosterdzaad", "mosterdsaus", "dijonmosterd",
                     "dijon", "mosterdpoeder", "mosterdolie", "mosterdkers",
                     "tafelmosterd", "grove mosterd",
                     # Hier zit meestal mosterd of mosterdzaad in.
                     "piccalilly", "mayonaise", "mayo", "fritessaus", "tartaarsaus",
                     "remoulade", "vinaigrette", "kerrie", "currypoeder",
                     "augurk", "augurken", "zilveruitjes", "amsterdamse uien"],
        "alt": "Mierikswortel of wasabi (minder intensief)",
        "alt_map": {
            "mosterd":      "Mierikswortelpasta of wasabi (voorzichtig doseren, is pittiger)",
            "dijonmosterd": "Mierikswortelpasta of een mespuntje wasabi",
            "dijon":        "Mierikswortelpasta of een mespuntje wasabi",
            "grove mosterd":"Mierikswortelpasta of wasabi (voorzichtig doseren)",
            "mosterdzaad":  "Fijngemalen komijnzaad of gemberpoeder voor pittigheid",
            "mosterdpoeder": "Wasabipoeder of fijngemalen komijn als alternatief",
            "piccalilly":   "Zoetzure groenten zonder mosterd (lees het etiket)",
            "mayonaise":    "Zelfgemaakt van eidooier, olie en citroensap",
            "mayo":         "Zelfgemaakt van eidooier, olie en citroensap",
            "fritessaus":   "Saus zonder mosterd (lees het etiket)",
            "tartaarsaus":  "Saus zonder mosterd (lees het etiket)",
            "remoulade":    "Saus zonder mosterd (lees het etiket)",
            "vinaigrette":  "Zelfgemaakte dressing van olie, azijn en een beetje honing",
            "kerrie":       "Kurkuma met komijn en koriander",
            "currypoeder":  "Kurkuma met komijn en koriander",
            "augurk":       "Verse komkommer met azijn en dille",
            "augurken":     "Verse komkommer met azijn en dille",
            "zilveruitjes": "Fijngesneden sjalot met een scheutje azijn",
            "amsterdamse uien": "Fijngesneden sjalot met een scheutje azijn",
        },
        "exceptions": [],
    },
    "sesam": {
        "triggers": ["sesam", "sesamzaad", "sesamolie", "tahini", "tahin",
                     "sesampasta", "sesambrood", "gomashio", "gomasio", "halva",
                     # Hier zit meestal sesam of tahin in.
                     "hummus", "hoemoes", "houmous", "baba ganoush", "baba ghanoush",
                     "za'atar", "zaatar", "dukkah", "furikake"],
        "alt": "Zonnebloempitten of lijnzaad",
        "alt_map": {
            "sesam":        "Geroosterde zonnebloempitten of maanzaad als garnering",
            "sesamzaad":    "Geroosterde zonnebloempitten of maanzaad als garnering",
            "sesamolie":    "Geroosterde walnootolie of avocado-olie (rijke smaak zonder sesam)",
            "tahini":       "Zonnebloemzaadpasta of pompoenpittpasta (vergelijkbare romige basis)",
            "tahin":        "Zonnebloemzaadpasta of pompoenpittpasta (vergelijkbare romige basis)",
            "sesampasta":   "Zonnebloemzaadpasta of pompoenpittpasta",
            "sesambrood":   "Brood zonder sesam (bijv. meerzadenbrood zonder sesam, controleer etiket)",
            "gomashio":     "Zeezout met geroosterde zonnebloempitten als sesamvrij kruidenzout",
            "halva":        "Zonnebloemhalva of dadel-notenspijs (controleer etiket op sesamvrij)",
            "gomasio":      "Zeezout met geroosterde zonnebloempitten als sesamvrij kruidenzout",
            "hummus":       "Zelfgemaakt van kikkererwten, olijfolie, citroen en komijn",
            "hoemoes":      "Zelfgemaakt van kikkererwten, olijfolie, citroen en komijn",
            "houmous":      "Zelfgemaakt van kikkererwten, olijfolie, citroen en komijn",
            "baba ganoush": "Geroosterde auberginepuree met olijfolie en citroen, zonder tahin",
            "baba ghanoush": "Geroosterde auberginepuree met olijfolie en citroen, zonder tahin",
            "za'atar":      "Tijm en oregano met sumak",
            "zaatar":       "Tijm en oregano met sumak",
            "dukkah":       "Mengsel van gehakte zonnebloempitten, komijn en koriander",
            "furikake":     "Verkruimelde nori met zeezout",
        },
        "exceptions": [],
    },
    "weekdieren": {
        "triggers": _WEEKDIEREN,
        "alt": "Champignons, hartjes van palm of stevige tofu",
        "alt_map": {
            "inktvis":          "Hartjes van palm of champignonreepjes (voor vergelijkbare textuur)",
            "pijlinktvis":      "Hartjes van palm of champignonreepjes (voor vergelijkbare textuur)",
            "octopus":          "Champignonpoten of stevige tofu (gegrild)",
            "mossel":           "Champignons in kruidenbouillon of zeewier-champignonmix",
            "mosselen":         "Champignons in kruidenbouillon of zeewier-champignonmix",
            "oester":           "Oesterzwam (vergelijkbare naam én textuur) of champignon",
            "oesters":          "Oesterzwam (vergelijkbare naam én textuur) of champignon",
            "sint-jakobsschelp":"Dikke plakken bleekselderij of bloemkoolroosjes (gebakken in boter)",
            "coquille":         "Dikke plakken bleekselderij of bloemkoolroosjes (gebakken in boter)",
            "jakobsschelp":     "Dikke plakken bleekselderij of bloemkoolroosjes (gebakken in boter)",
            "calamari":         "Hartjes van palm of champignonreepjes (voor vergelijkbare textuur)",
            "calamares":        "Hartjes van palm of champignonreepjes (voor vergelijkbare textuur)",
            "squid":            "Hartjes van palm of champignonreepjes (voor vergelijkbare textuur)",
            "sepia":            "Hartjes van palm of champignonreepjes (voor vergelijkbare textuur)",
            "kokkel":           "Champignons in kruidenbouillon of zeewier-champignonmix",
            "kokkels":          "Champignons in kruidenbouillon of zeewier-champignonmix",
            "vongole":          "Champignons in kruidenbouillon of zeewier-champignonmix",
        },
        "exceptions": [],
    },
    "lupine": {
        "triggers": ["lupine", "lupinebloem", "lupinezaad", "lupinemeel",
                     "lupinepasta"],
        "alt": "Kikkererwten of rijstmeel",
        "alt_map": {
            "lupinebloem":  "Rijstmeel of boekweitmeel (voor vergelijkbare textuur in bakken)",
            "lupinemeel":   "Rijstmeel of boekweitmeel (voor vergelijkbare textuur in bakken)",
            "lupinezaad":   "Kikkererwten of groene linzen (vergelijkbare eiwitrijke peulvrucht)",
            "lupinepasta":  "Rijstpasta of kikkererwtenspasta (eiwitrijk)",
        },
        "exceptions": [],
    },
    "sulfiet": {
        "triggers": ["sulfiet", "sulfieten", "zwaveldioxide", "wijn", "rode wijn",
                     "witte wijn", "porto", "sherry", "wijnazijn",
                     "gedroogde abrikozen", "rozijnen", "sultana's", "krenten",
                     "port", "marsala", "madeira", "vermout", "champagne", "prosecco",
                     "cava", "cider", "roséwijn", "balsamico",
                     "gedroogd fruit", "gedroogde vruchten", "zuidvruchten",
                     "gedroogde vijgen", "gedroogde pruimen", "gedroogde mango",
                     "gedroogde appel", "tutti frutti", "sukade",
                     "gekonfijt", "gekonfijte", "bigarreaux"],
        # kookwijn, rijstwijn
        "heads": ["wijn"],
        "alt": "Vers alternatief zonder sulfiet (controleer etiket)",
        "alt_map": {
            "wijn":              "Verjus (ongerijpt druivensap) of druivensap zonder additieven",
            "rode wijn":         "Granaatappelsap of druivensap (rood) als sulfietvrij alternatief",
            "witte wijn":        "Verjus of water met een extra kneepje citroensap (voor friszure diepte)",
            "porto":             "Granaatappelsap of sulfietvrije portostijl-druivensap",
            "sherry":            "Appelsap of verjus",
            "gedroogde abrikozen": "Verse abrikozen of sulfietvrije gedroogde abrikozen (onzwaveld, controleer etiket)",
            "rozijnen":          "Verse druiven (gehalveerd) of sulfietvrije rozijnen",
            "krenten":           "Verse druiven (gehalveerd) of sulfietvrije krenten",
            "sultana's":         "Verse druiven (gehalveerd) of sulfietvrije rozijnen",
            "port":              "Granaatappelsap of druivensap zonder additieven",
            "marsala":           "Druivensap zonder additieven met een scheutje citroensap",
            "madeira":           "Druivensap zonder additieven met een scheutje citroensap",
            "vermout":           "Verjus of water met een extra kneepje citroensap",
            "champagne":         "Bruiswater met een scheutje druivensap zonder additieven",
            "prosecco":          "Bruiswater met een scheutje druivensap zonder additieven",
            "cava":              "Bruiswater met een scheutje druivensap zonder additieven",
            "cider":             "Appelsap zonder additieven",
            "wijnazijn":         "Citroensap of azijn zonder sulfiet (lees het etiket)",
            "balsamico":         "Citroensap met een beetje honing",
        },
        "exceptions": ["wijnazijn naturel"],
    },
}

# ── Gedeelde vlees- en vislijsten ────────────────────────────────────────────

_VLEES = [
    # Algemeen
    "vlees", "vleesje", "vleesjes", "vleesproduct", "vleesproducten",
    "vleesgerecht", "vleessoort", "vleessoorten", "vleeswaar", "vleeswaren",
    "gegrild vlees", "gebraden vlees", "gestoofd vlees",
    # Kip & gevogelte
    "kip", "kipje", "kipjes", "kippen",
    "kipfilet", "kipfilets", "kipfiletstukje", "kipfiletstukjes",
    "kippenborst", "kippenborstje", "kippenborstjes", "kipborst",
    "kippendij", "kippendijen", "kippendijfilet", "kippendijfilets",
    "kipdij", "kipdijen", "kipdijfilet", "kipdijfilets",
    "kippenbouten", "kippenbout", "kippenboutje", "kippenboutjes",
    "kippenpoot", "kippenpootje", "kippenpootjes",
    "kippenvleugel", "kippenvleugels", "kippenvleugeltje", "kippenvleugeltjes",
    "kipvleugel", "kipvleugels", "kipvleugeltje", "kipvleugeltjes",
    "kipsate", "kippensate", "kipsateetje", "kipsaté",
    "hele kip", "halve kip",
    "kipkluif", "kipkluifjes",
    "kipstukje", "kipstukjes",
    "kippenhap", "kippenhapjes",
    "kipnuggets", "kip nuggets", "chicken nuggets",
    "chicken", "chicken breast", "chicken thigh",
    "popcorn chicken", "crispy chicken",
    # Kalkoen
    "kalkoen", "kalkoentje", "kalkoenen",
    "kalkoenfilet", "kalkoenfilets",
    "kalkoendij", "kalkoendijen",
    "kalkoenborst", "kalkoenborstje",
    "kalkoengehakt",
    "kalkoenrollade",
    # Overig gevogelte
    "eend", "eendje", "eenden",
    "eendenborst", "eendenborstje",
    "eendenbout", "eendenboutje",
    "eendenvet", "confit de canard",
    "gans", "ganzenborst", "ganzenvet",
    "parelhoen", "fazant", "duif", "kwartel", "kwarteltje",
    "struisvogel", "struisvogelfilet",
    "guinea fowl",
    # Rund
    "rund", "rundvlees",
    "gehakt", "gehaktje",
    "rundergehakt",
    "biefstuk", "biefstukje", "biefstukjes",
    "ribeye", "rib-eye", "ribeyesteak",
    "ossenhaas", "ossenhaasje",
    "entrecote", "entrecôte",
    "tartaar", "tartaartje",
    "rosbief", "rosbiefje",
    "bavette",
    "tomahawk", "tomahawksteak",
    "draadjesvlees",
    "stoofvlees", "stoofvleesje",
    "sucadelap", "sucadelapje", "sucadelappen",
    "kogelbiefstuk",
    "contrefilet",
    "runderhaas",
    "longhaas",
    "t-bone", "t-bone steak", "tbone",
    "côte de boeuf", "cote de boeuf",
    "runderrib", "runderribben",
    "runderrollade",
    "rundersteak", "steakje",
    "brisket", "runderborst",
    "flank steak", "flanksteak",
    "flat iron", "flat iron steak",
    "picanha",
    "hanger steak",
    "chuck",
    "runderburger", "runderburgertje",
    "ox cheek", "wangvlees", "runderwang",
    # Kalf
    "kalf", "kalfje", "kalveren",
    "kalfsvlees",
    "kalfsschnitzel",
    "kalfsfricandeau",
    "kalfsbiefstuk", "kalfsbiefstukje",
    "kalfsoester",
    "kalfsrollade",
    "kalfsschouder",
    "kalfskotelet", "kalfskoteletten",
    "kalfsburger",
    "kalfswang", "kalfswangen",
    "kalfsgehakt",
    "kalfsstoofvlees",
    "veal",
    # Varken
    "varken", "varkentje", "varkens",
    "varkensvlees",
    "varkenshaas", "varkenshaasje",
    "varkensbuik", "varkensbuikje",
    "buikspek", "buikspekje",
    "spek", "spekje", "spekjes",
    "speklap", "speklapje", "speklappen",
    "spekreepjes", "spekreepje",
    "spekkubus", "spekkubusjes",
    "gerookt spek",
    "ham", "hammetje", "hammetjes",
    "hamreepje", "hamreepjes",
    "hamblok",
    "gekookte ham", "gerookte ham",
    "parmaham", "serranoham", "bayonneham", "kookham", "rookham",
    "landham", "boerenham", "achterham", "voorham",
    "bacon", "baconreepje", "baconreepjes", "baconblokjes",
    "pancetta",
    "prosciutto", "prosciutto crudo", "prosciutto cotto",
    "mortadella",
    "coppa", "bresaola",
    "worst", "worstje", "worstjes",
    "braadworst", "braadworstje",
    "rookworst", "rookworstje",
    "metworst",
    "knakworst", "knakworstje", "knakworstjes",
    "chorizo", "chorizoslice",
    "salami", "salamislice", "salamiplak",
    "leverworst", "leverworstje",
    "bloedworst",
    "frankfurter", "frankfurterworst",
    "hotdog", "hot dog", "hotdogworst",
    "wiener", "wienertje",
    "cervelaat",
    "pepperoni",
    "karbonade", "karbonaadje", "karbonaadjes",
    "schouderkarbonade",
    "ribkarbonade",
    "kotelet", "koteletten",
    "spareribs", "sparerib", "spareribbetje",
    "babyback ribs", "baby back ribs",
    "pulled pork",
    "procureur",
    "varkensschouder", "varkensschouderlapje",
    "varkensnek",
    "rollade", "rolladetje",
    "gehaktbal", "gehaktballetje", "gehaktballen", "gehaktballetjes",
    "hamburger", "hamburgertje",
    "slavink", "slavinkje", "slavinkjes",
    "halfom", "half-om-half",
    "frikandel", "frikandellen", "frikadel",
    "kroket", "kroketten",
    "saucijs", "saucijsje", "saucijsjes",
    "lardo",
    "guanciale",
    "pork belly", "pork chop", "pork loin",
    "krabbetjes", "casselerrib", "kassler", "zult", "saucijzen",
    "bitterbal", "bitterballen",
    # Dierlijk vet
    "reuzel", "smout", "rundvet", "ossewit",
    # Lam & schaap
    "lam", "lammetje", "lammeren",
    "lamsvlees",
    "lamsgehakt",
    "lamsrack", "lamsrackje",
    "lamsschouder",
    "lamsbout", "lamsboutje",
    "lamskoteletten", "lamskotelet",
    "lamsnek",
    "lamsrib", "lamsribben",
    "lamsbiefstuk",
    "schaap", "schapenvlees",
    "mutton", "lamb",
    "lamsrollade",
    "lamsfilet",
    # Geit
    "geit", "geitenvlees", "geitje",
    # Wild
    "wild",
    "wildzwijn", "wildzwijngehakt", "wildzwijnfilet",
    "ree", "reefilet", "reebiefstuk",
    "hert", "hertenvlees", "hertenbiefstuk", "hertenstoofvlees",
    "hertenrug", "hertenfilet",
    "haas", "hazenpeper", "hazenrug",
    "konijn", "konijntje", "konijnenrug", "konijnenbouten",
    "eland", "rendier",
    "wild zwijn",
    "fazantenborst",
    "everzwijn",
    # Orgaanvlees & slachtafval
    "lever", "levertje",
    "nieren", "niertjes", "nier",
    "runderhart", "kalfshart", "varkenshart", "kippenhart", "kippenhartjes", "eendenhart",
    "tong", "tongpunt",
    "zwezerik",
    "hersenen",
    "pens", "pensje",
    "ossenstaart", "ossenstaartje",
    "hoofdkaas",
    "mergpijp",
    # Verwerkte producten
    "schnitzel", "schnitzels", "schnitzeltje",
    "cordon bleu", "cordon-bleu",
    "kipschnitzel", "kalkoenSchnitzel",
    "gehaktschijf",
    "vleesbrood",
    "paté", "pate", "paté de campagne",
    "rillettes",
    "terrine",
    "steak haché",
]

_VIS = [
    # Algemeen
    "vis", "visje", "visjes", "vissen",
    "visgerecht", "vissoort", "visproduct", "visproducten",
    "zeevruchten", "seafood",
    "filet", "visfilet", "visfiletje",
    # Zoetwatervis
    "forel", "foreltje", "regenboogforel", "beekforel",
    "zalm", "zalmfilet", "zalmsteak", "zalmstukje",
    "snoekbaars", "snoek",
    "baars", "baarsfilet",
    "karper",
    "paling", "palingetje", "gerookte paling",
    "aal", "aaltje",
    "spiering",
    "meerval",
    "brasem",
    "winde",
    "blankvoorn",
    "kolblei",
    "pos",
    # Zeevis — wit
    "kabeljauw", "kabeljauwfilet", "kabeljauwsteak",
    "wijting", "wijtingfilet",
    "schelvis", "schelvisfilet",
    "pollak", "pollakfilet",
    "koolvis", "koolvisfilet",
    "leng",
    "heilbot", "heilbotfilet",
    "tarbot",
    "griet",
    "bot", "botfilet",
    "zeetong", "tongfilet",
    "schol", "scholfilet",
    "tongschar",
    "zeebaars", "zeebaarsfilet",
    "mul", "mulfilet",
    "harder",
    "dorade", "zeebrasem",
    "roodbaars", "roodbaarfilet",
    "zeekarper",
    "zeebarbeel",
    "pangasius", "pangasiusfilet",
    "tilapia", "tilapiafilet",
    "wolfsbaars",
    # Zeevis — vet/blauw
    "haring", "haringetje", "maatjesharing", "maatjes",
    "makreel", "makreelfilet",
    "tonijn", "tonijnsteak", "tonijnfilet",
    "sardine", "sardinetje", "sardientje",
    "ansjovis", "ansjovisfilet",
    "sprot",
    "pilchard",
    "bonito",
    # Exotisch & bijzonder
    "rog", "rogvleugel",
    "haai", "haaienvin",
    "zwaardvis", "zwaardvisfilet",
    "barracuda",
    "mahi-mahi", "mahi mahi",
    "snapper", "rode snapper",
    "grouper",
    "wahoo",
    "amberjack",
    "zeewolf",
    "lotte", "zeeduivel",
    "monkfish",
    # Gerookt / gezouten / geconserveerd
    "gerookte zalm", "gerookte zalmfilet",
    "gerookte makreel",
    "gerookte haring",
    "gerookte forel",
    "bokking",
    "rollmops",
    "gezouten haring",
    "gravad lax", "gravlax",
    "lox",
    "gedroogde vis", "stockvis", "klipvis", "bacalao",
    # Sauzen & pasta's met vis
    "vissaus", "fish sauce",
    "worcestershiresaus", "worcestershire",
    "anchovypasta", "anchovy", "anchovies",
    "garnalencocktail", "krabbensalade",
    "vispasta", "visspread",
    "tarama", "taramasalata",
    # Schaaldieren
    "garnaal", "garnalen", "garnaaltje", "garnaaltjes",
    "grijze garnaal", "roze garnaal", "tijgergarnaal",
    "noordzeegarnaal",
    "kreeft", "zeekreeft",
    "rivierkreeft",
    "homard",
    "krab", "krabpoot", "krabstick", "krabvlees",
    "koningskrab", "sneeuwkrab",
    "scampi", "scampispies",
    "langoustine", "langoustines",
    "langoustine staart",
    "gamba", "gamba's", "gambas",
    "crevetten",
    "zijdegarnaal",
    "mantis garnaal",
    "lobster",
    "prawn", "shrimp",
    # Weekdieren — tweekleppigen
    "mossel", "mosselen", "mosseltje", "mosseltjes",
    "oester", "oesters", "oestertje",
    "kokkel", "kokkels",
    "venusschelp", "venusschelpen",
    "sint-jakobsschelp", "sint jakobsschelp", "coquille", "coquilles",
    "tapijtschelp",
    "mesheft", "mesheften",
    "zwaardschede",
    "clam", "clams",
    # Weekdieren — koppotigen
    "inktvis", "inktvissen", "inktvistentakel",
    "calamari", "calamares",
    "pijlinktvis",
    "octopus", "octopuspoot",
    "sepia", "zeekat",
    "squid",
    # Weekdieren — slakken
    "zeeslak",
    "alikruik",
    "abalone",
    # Sushi & Japanse context
    "sashimi",
    "nigiri",
    "maki",
    "temaki",
    "unagi",
    "ikura",
    "tobiko",
    "kuit", "viskuit", "kaviaar", "caviar",
    "lumpviskaviaar",
]

# ── Diet mapping ─────────────────────────────────────────────────────────────

DIET_MAP = {
    "vegetarisch": {
        "triggers": _VLEES + _VIS + [
            "kippenbouillon", "runderbouillon", "vleesbouillon", "visbouillon",
            "gelatine", "worcestersaus", "worcester", "kroepoek", "gyros",
            "shoarma", "kebab", "döner", "carpaccio", "riblap", "riblappen",
            "duivenborst", "dashi", "bonitovlokken", "surimi", "trassi", "terasi",
        ],
        "heads": _VLEES_HEADS,
        "head_exceptions": _VLEES_HEAD_EXCEPTIONS,
        "compound_skip": PLANT_PREFIXES,
        # maiskip is gewoon kip
        "head_skip": {"kip": ("vega", "vegan", "plantaardig", "soja", "tofu")},
        # geitenkaas en kippenei zijn geen vlees
        "tail_exclude": DAIRY_TAILS,
        "alt": "Tofu, tempeh, jackfruit, seitan of peulvruchten",
        "alt_map": {
            "kip":              "Vegan kipstukjes of grote stukken oesterzwam",
            "kipfilet":         "Vegan kipstukjes of stevige blokjes tofu",
            "kipfilets":        "Vegan kipstukjes of stevige blokjes tofu",
            "spek":             "Gerookte tofu-blokjes of vegan spekreepjes",
            "spekreepjes":      "Gerookte tofu-blokjes of vegan spekreepjes",
            "spekreepje":       "Gerookte tofu-blokjes of vegan spekreepje",
            "kippenbouillon":   "Krachtige groentebouillon (of zelfgetrokken van ui, wortel en selderij)",
            "runderbouillon":   "Krachtige groentebouillon met een scheutje sojasaus voor diepte",
            "vleesbouillon":    "Groentebouillon versterkt met miso of sojasaus",
            "gelatine":         "Agar-agar of pectine",
            "worcestersaus":    "Vegetarische worcestersaus (zonder ansjovis) of sojasaus",
            "worcester":        "Vegetarische worcestersaus (zonder ansjovis) of sojasaus",
            "garnalen":         "Koningsoesterzwammen (in schijfjes, voor vergelijkbare textuur) of vegan garnalen",
            "gamba":            "Koningsoesterzwammen of vegan garnalen",
            "gamba's":          "Koningsoesterzwammen of vegan garnalen",
            "gambas":           "Koningsoesterzwammen of vegan garnalen",
        },
        "exceptions": [
            "bloemkool", "nootmuskaat", *_GEHAKT_BEREIDING,
        ],
    },
    "vegan": {
        "triggers": _VLEES + _VIS + _ZUIVEL + _EI + [
            "honing", "gelatine",
            # Bouillon en sauzen op basis van vlees of vis
            "kippenbouillon", "runderbouillon", "vleesbouillon", "visbouillon",
            "worcestersaus", "worcester", "kroepoek", "gyros", "shoarma", "kebab",
            "döner", "carpaccio", "riblap", "riblappen", "duivenborst", "dashi",
            "bonitovlokken", "surimi", "trassi", "terasi", "bijenwas",
        ],
        "heads": _VLEES_HEADS + _ZUIVEL_HEADS + _EI_HEADS,
        "head_exceptions": _ZUIVEL_HEAD_EXCEPTIONS + _VLEES_HEAD_EXCEPTIONS,
        "compound_skip": PLANT_PREFIXES,
        "head_skip": {"kip": ("vega", "vegan", "plantaardig", "soja", "tofu")},
        "alt": "Plantaardig alternatief (tofu, sojamelk, lijnzaad-ei, agave)",
        # Zuivel: dezelfde vervangers als bij lactose, met hieronder alleen wat bij vegan anders is.
        "alt_map": {
            **ALLERGEN_MAP["lactose"]["alt_map"],
            "melk":          "Havermelk, sojamelk of amandelmelk",
            "roomboter bladerdeeg": "Plantaardig bladerdeeg",
            "boter bladerdeeg":   "Plantaardig bladerdeeg",
            "ijs":           "Kokosijs, sojaijs of haverijs",
            "roomkaas":      "Vegan roomkaas naturel op basis van soja of kokosolie",
            "kip":           "Vegan kipstukjes of oesterzwam",
            "kipfilet":      "Vegan kipstukjes of stevige tofu",
            "kipfilets":     "Vegan kipstukjes of stevige tofu",
            "ei":            "Lijnzaad-ei (1 el lijnzaad + 3 el water) of aquafaba",
            "eieren":        "Lijnzaad-ei (1 el lijnzaad + 3 el water) of aquafaba",
            "eigeel":        "Aquafaba of soja-eigeel",
            "eiwit":         "Aquafaba (stijfgeklopt)",
            "mayonaise":     "Vegane mayonaise",
            "honing":           "Agavesiroop of ahornsiroop",
            "gelatine":         "Agar-agar",
            "gehakt":           "Vegan gehakt op basis van soja of erwten of linzenballetjes",
            "rundergehakt":     "Vegan gehakt op basis van soja of erwten of gekruide linzen",
            "kippenbouillon":   "Krachtige groentebouillon (of zelfgetrokken van ui, wortel en selderij)",
            "runderbouillon":   "Krachtige groentebouillon met een scheutje sojasaus of miso voor diepte",
            "vleesbouillon":    "Groentebouillon versterkt met miso of sojasaus",
            "pesto":            "Vegan pesto (lees het etiket) of zelfgemaakt met edelgistvlokken",
            "groene pesto":     "Vegan pesto (lees het etiket) of zelfgemaakt met edelgistvlokken",
            "rode pesto":       "Vegan pesto (lees het etiket) of zelfgemaakt met edelgistvlokken",
            "pestosaus":        "Vegan pesto (lees het etiket) of zelfgemaakt met edelgistvlokken",
            "bijenwas":         "Candelillawas of carnaubawas",
        },
        "exceptions": [
            "bloemkool", "nootmuskaat", "kokosmelk", "amandelmelk",
            "havermelk", "sojamelk", "kokosroom", "kokosboter", *_GEHAKT_BEREIDING,
        ],
    },
    "keto": {
        "triggers": _SUIKER + _GLUTENGRAAN + _GRAAN_OVERIG + _PEULVRUCHTEN + [
            "aardappel", "aardappelen", "zoete aardappel", "friet", "patat", "chips",
            "zetmeel", "tapioca", "arrowroot",
            "banaan", "bananen", "druiven", "mango", "ananas", "meloen", "vijg",
            "dadel", "rozijnen", "krenten",
            "appelsap", "sinaasappelsap", "druivensap", "vruchtensap",
            "erwten", "doperwten", "doperwtjes", "jam", "ketjap", "kecap", "ketchup",
            "hoisin", "hoisinsaus", "teriyaki",
        ],
        # paneermeel, pizzadeeg, vanillesuiker, kidneybonen
        "heads": _GRAAN_HEADS + _SUIKER_HEADS + ["bonen", "zetmeel", "ketchup"],
        "head_skip": {
            # Meel van noten en zaden heeft weinig koolhydraten.
            "meel": ("amandel", "kokos", "lijnzaad", "hazelnoot", "lupine", "sesam",
                     "zonnebloem", "pompoenpit", "noten", "walnoot"),
            "bloem": ("amandel", "kokos", "lupine"),
            "bonen": _GEEN_PEULVRUCHT,
        },
        "alt": "Bloemkool, courgette, selderij, noten, zaden of konjac",
        "alt_map": {
            "rijst":        "Bloemkoolrijst of broccolirijst",
            "basmatirijst": "Bloemkoolrijst of broccolirijst",
            "pasta":        "Courgetti (courgette-slierten) of pompoenspaghetti",
            "spaghetti":    "Courgetti (courgette-slierten) of pompoenspaghetti",
            "macaroni":     "Bloemkoolroosjes of konjac-macaroni",
            "penne":        "Courgette-stukjes of konjac-pasta",
            "fusilli":      "Courgetti of konjac-pasta",
            "rigatoni":     "Courgette-rollen (dikke plakken courgette) of Palmini (harten van palm)",
            "tagliatelle":  "Courgetti of palmini-linten",
            "fettuccine":   "Courgetti of palmini-linten",
            "lasagne":      "Plakken courgette of aubergine als lasagnebladen",
            "lasagnebladen":"Plakken courgette of aubergine als lasagnebladen",
            "bloem":        "Amandelmeel of lupinemeel (niet geschikt voor alle recepten)",
            "meel":         "Amandelmeel of kokosmeel",
            "mango":        "Avocado (voor romigheid) of kokoschunks (voor zoetheid)",
            "banaan":       "Avocado (in smoothies) of bevroren bloemkool met vanille",
            "aardappel":    "Knolselderij of bloemkool (gestoofd of geprakt)",
            "aardappelen":  "Knolselderij of bloemkool (gestoofd of geprakt)",
            "zoete aardappel": "Pompoen of knolselderij",
            "suiker":       "Erythritol of stevia (doseer voorzichtig, is zoeter)",
            "honing":       "Erythritol of stevia",
            "zetmeel":      "Xanthaangom (heel weinig nodig)",
            "maizena":      "Xanthaangom (heel weinig nodig)",
            "maïzena":      "Xanthaangom (heel weinig nodig)",
            "bonen":        "Sperziebonen of courgette",
            "ketchup":      "Tomatenpuree met azijn en zoetstof",
            "ketjap":       "Sojasaus met een beetje zoetstof",
            "kecap":        "Sojasaus met een beetje zoetstof",
            "hoisin":       "Sojasaus met een beetje zoetstof en vijfkruidenpoeder",
            "hoisinsaus":   "Sojasaus met een beetje zoetstof en vijfkruidenpoeder",
            "teriyaki":     "Sojasaus met een beetje zoetstof en gember",
            "jam":          "Suikervrije jam van chiazaad",
            "siroop":       "Suikervrije siroop",
            "stroop":       "Suikervrije siroop",
            "ahornsiroop":  "Suikervrije siroop",
            "wrap":         "Slabladeren of een dunne omelet",
            "tortilla":     "Slabladeren of een dunne omelet",
            "brood":        "Slabladeren of een bakmix van amandelmeel",
            "broodje":      "Slabladeren of een bakmix van amandelmeel",
            "broodjes":     "Slabladeren of een bakmix van amandelmeel",
            "paneermeel":   "Amandelmeel of fijngemalen varkenszwoerd",
            "rijstmeel":    "Amandelmeel of kokosmeel",
            "rijstbloem":   "Amandelmeel of kokosmeel",
            "maismeel":     "Amandelmeel of kokosmeel",
            "maïsmeel":     "Amandelmeel of kokosmeel",
            "rijstnoedels": "Courgetti of shirataki (konjac)",
            "noedels":      "Courgetti of shirataki (konjac)",
            "mie":          "Courgetti of shirataki (konjac)",
            "rijstpapier":  "Slabladeren",
        },
        "exceptions": ["bloemkool", "maisolie", "maïsolie", "rijstolie", "rijstazijn",
                       "groene bonen"],
    },
    "halal": {
        "triggers": _VARKEN + _ALCOHOL + ["gelatine"],
        # gemberbier is fris
        "heads": _ALCOHOL_HEADS + _VARKEN_HEADS,
        "head_exceptions": _VLEES_HEAD_EXCEPTIONS,
        "compound_skip": ("gember", "wortel"),
        "head_skip": {"spek": _GEEN_VARKEN, "ham": _GEEN_VARKEN},
        "tail_exclude": DAIRY_TAILS,
        "alt": "Halal-variant of plantaardige gelatine (agar-agar)",
        "alt_map": {
            "spek":       "Halal kippenspek of gerookte kalkoenreepjes",
            "speklap":    "Halal kippenspek of gerookte kalkoenreepjes",
            "bacon":      "Halal kippenspek of gerookte kalkoenreepjes",
            "ham":        "Halal kippenham of kalkoenborstplakken",
            "prosciutto": "Halal kalkoenprosciutto of gerookte kipfiletplakken",
            "pancetta":   "Halal kalkoenspek of kippenspek",
            "worst":      "Halal worst (bijv. kalkoenrookworst of kipworst)",
            "rookworst":  "Halal rookworst (bijv. kalkoenrookworst)",
            "knakworst":  "Halal knakworst van kip of kalkoen",
            "chorizo":    "Halal kippenchorizo of lamsworst met paprika en kruiden",
            "salami":     "Halal salami van kip of kalkoen",
            "wijn":       "Alcoholvrije wijn of druivensap",
            "rode wijn":  "Alcoholvrije rode wijn of granaatappelsap",
            "witte wijn": "Alcoholvrije witte wijn of appelsap",
            "bier":       "Alcoholvrij bier of gevogeltebouillon",
            "wijnazijn":  "Appelazijn of citroensap",
            "reuzel":     "Plantaardige olie of rundvet van halal geslacht vlees",
            "gelatine":   "Agar-agar of pectine (fruit)",
        },
        "exceptions": [],
    },
    "paleo": {
        "triggers": _GLUTENGRAAN + _GRAAN_OVERIG + _PEULVRUCHTEN + _ZUIVEL + [
            "erwten", "doperwten", "doperwtjes", "pinda", "soja", "tofu", "tofoe",
            "tahoe", "tempeh", "edamame", "ketjap", "kecap", "hoisin", "hoisinsaus",
            "teriyaki",
            # Geraffineerde suiker; honing en ahornsiroop passen met mate wel.
            "suiker", "basterdsuiker", "poedersuiker", "rietsuiker", "kristalsuiker",
            "kandijsuiker", "glucosestroop", "glucosesiroop", "fructosestroop",
            "maltosestroop", "invertsuiker", "schenkstroop", "keukenstroop",
            "aardappel",
        ],
        # paneermeel, kookroom, geitenkaas, vanillesuiker, kidneybonen
        "heads": _GRAAN_HEADS + _ZUIVEL_HEADS + ["suiker", "bonen"],
        "head_exceptions": _ZUIVEL_HEAD_EXCEPTIONS,
        "compound_skip": PLANT_PREFIXES,
        "head_skip": {
            "meel": ("amandel", "kokos", "cassave", "tapioca", "arrowroot", "lijnzaad",
                     "hazelnoot", "noten", "walnoot", "kastanje", "bananen", "zoete",
                     "pompoenpit", "zonnebloem", "sesam", "tijgernoot"),
            "bloem": ("amandel", "kokos", "cassave"),
            **_GRAAN_HEAD_ALLES,
            "noedels": ("konjac", "courgette", "zoete", "kelp"),
            "suiker": (),
            "bonen": _GEEN_PEULVRUCHT,
        },
        "alt": "Groenten, fruit, vlees, vis, noten of zaden",
        "alt_map": {
            "aardappel":   "Zoete aardappel, knolselderij of pastinaak",
            "aardappelen": "Zoete aardappel, knolselderij of pastinaak",
            "rijst":       "Bloemkoolrijst of pompoenblokjes",
            "pasta":       "Courgetti (courgette-slierten) of palmini (harten van palm)",
            "spaghetti":   "Courgetti (courgette-slierten) of pompoenspaghetti",
            "brood":       "Sla als wrap of paleo-brood van cassavemeel",
            "bloem":       "Amandelsmeel, kokosmeel of cassavemeel",
            "meel":        "Amandelsmeel, kokosmeel of cassavemeel",
            "melk":        "Kokosmelk of amandelmelk (ongezoet)",
            "room":        "Kokosroom of cashewroom",
            "yoghurt":     "Kokosyoghurt (ongezoet) of cashew-yoghurt",
            "kaas":        "Cashewkaas of voedingsgist voor smaak",
            "kwark":       "Kokosyoghurt (dik, ongezoet) of cashewcrème",
            "suiker":      "Honing, ahornsiroop of dadels (met mate)",
            "boter":       "Ghee of kokosolie",
            "roomboter":   "Ghee of kokosolie",
            "slagroom":    "Kokosroom (opgeklopt)",
            "pinda":       "Amandelen of walnoten (echte noten)",
            "pinda's":     "Gehakte amandelen of cashews (notenalternatief)",
            "pindakaas":   "Amandelboter of cashewpasta",
            "soja":        "Kokos aminos",
            "sojasaus":    "Coconut aminos als sojasausvervanger",
            "ketjap":      "Kokos aminos",
            "bonen":       "Zoete aardappel of bloemkoolroosjes als vulling",
            "linzen":      "Fijngehakte paddenstoelen of zoete aardappel",
            "kikkererwten":"Bloemkool of pastinaak als vervanger in stoofgerechten",
            "paneermeel":  "Amandelmeel of fijngemalen kokos",
            "rijstmeel":   "Cassavemeel of amandelmeel",
            "rijstbloem":  "Cassavemeel of amandelmeel",
            "maismeel":    "Cassavemeel of amandelmeel",
            "maïsmeel":    "Cassavemeel of amandelmeel",
            "rijstnoedels": "Courgetti of slierten van zoete aardappel",
            "noedels":     "Courgetti of slierten van zoete aardappel",
            "mie":         "Courgetti of slierten van zoete aardappel",
            "maizena":     "Arrowroot of tapiocameel",
            "maïzena":     "Arrowroot of tapiocameel",
        },
        "exceptions": ["zoete aardappel", "kokosmelk", "kokosroom",
                       "kokosboter", "amandelmelk", "ghee", "groene bonen",
                       "rijstazijn"],
    },
    "fodmap": {
        "triggers": [
            # Fructanen: de ui-familie
            "ui", "uien", "uitje", "uitjes", "sjalot", "sjalotten", "ajuin",
            "prei", "lente-ui", "lenteui", "bosui", "knoflook", "daslook",
            # Fructanen: tarwe, rogge, gerst en spelt, en wat daarvan gemaakt is
            *_GLUTENGRAAN,
            # Fructanen: groenten en toevoegingen
            "asperge", "asperges", "artisjok", "spruitjes", "spruiten", "savooiekool",
            "inuline", "cichorei", "aardpeer", "topinamboer",
            # Hier zit bijna altijd ui of knoflook in.
            "bouillon", "fond", "soepgroente", "soepgroenten",
            "pesto", "groene pesto", "rode pesto", "pestosaus", "aioli", "aïoli",
            "tzatziki",
            # GOS: peulvruchten en sommige noten
            *_PEULVRUCHTEN, "erwten", "doperwten", "doperwtjes", "bruine bonen",
            "hummus", "hoemoes", "houmous",
            "cashew", "pistache",
            # Lactose
            "melk", "yoghurt", "kwark", "slagroom", "room", "ijs", "vla", "pudding",
            "custard", "zachte kaas", "roomkaas", "mascarpone", "ricotta", "zure room",
            "cottage cheese", "hüttenkäse", "huttenkase",
            # Fructose en polyolen: fruit en zoetmiddelen
            "appel", "peer", "peren", "mango", "watermeloen", "kers", "kersen",
            "pruim", "pruimen", "perzik", "nectarine", "abrikoos", "abrikozen",
            "vijg", "lychee", "braam", "bramen", "dadel",
            "honing", "agave", "agavesiroop", "fructose", "fructosestroop",
            "glucose-fructosestroop",
            "sorbitol", "xylitol", "mannitol", "maltitol", "isomalt",
            # Polyolen: groenten en paddenstoelen
            "champignon", "champignons", "paddenstoel", "paddenstoelen",
            "paddestoel", "paddestoelen", "portobello", "shiitake",
            "bloemkool", "avocado", "sugarsnaps", "peultjes",
        ],
        # patentbloem, roggebrood, kidneybonen, karnemelk, kastanjechampignons, groentebouillon
        "heads": _GRAAN_HEADS + ["bonen", "melk", "yoghurt", "vla",
                                 "champignon", "champignons", "bouillon", "fond",
                                 "bouillonblokje", "bouillonblokjes", "bouillontablet", "bouillonpoeder"],
        "head_exceptions": ["zetmeel"],
        "compound_skip": GLUTEN_FREE_PREFIXES,
        "head_skip": {
            **_GRAAN_HEAD_SKIP,
            "bonen": _GEEN_PEULVRUCHT,
            "melk": PLANT_PREFIXES, "yoghurt": PLANT_PREFIXES, "vla": PLANT_PREFIXES,
            "champignon": (), "champignons": (), "bouillon": (), "fond": (),
            "bouillonblokje": (), "bouillonblokjes": (), "bouillontablet": (),
            "bouillonpoeder": (),
        },
        "alt": "Geen vaste vervanger bekend; kies een FODMAP-arme variant",
        "alt_map": {
            "knoflook": "Knoflookolie (stukjes uitgezeefd) of een snufje Asafoetida (duivelsdrek)",
            "ui":       "Alleen het groene gedeelte van bosui of verse bieslook",
            "uien":     "Alleen het groene gedeelte van bosui of verse bieslook",
            "uitje":    "Alleen het groene gedeelte van bosui of verse bieslook",
            "uitjes":   "Alleen het groene gedeelte van bosui of verse bieslook",
            "sjalot":   "Alleen het groene gedeelte van bosui of verse bieslook",
            "sjalotten":"Alleen het groene gedeelte van bosui of verse bieslook",
            "prei":           "De groene toppen van prei of bosui",
            "bosui":          "De groene toppen van bosui",
            "champignon":     "Oesterzwammen",
            "champignons":    "Oesterzwammen",
            "paddenstoel":    "Oesterzwammen",
            "paddenstoelen":  "Oesterzwammen",
            "paddestoel":     "Oesterzwammen",
            "paddestoelen":   "Oesterzwammen",
            "portobello":     "Oesterzwammen",
            "shiitake":       "Oesterzwammen",
            "bloemkool":      "Broccoli of courgette",
            "avocado":        "Komkommer of courgette (voor vergelijkbare frisheid)",
            "melk":           "Lactosevrije melk of amandelmelk",
            "vla":            "Lactosevrije vla",
            "pudding":        "Lactosevrije pudding",
            "custard":        "Lactosevrije custard",
            "cottage cheese": "Lactosevrije kwark of feta",
            "hüttenkäse":     "Lactosevrije kwark of feta",
            "huttenkase":     "Lactosevrije kwark of feta",
            "yoghurt":        "Lactosevrije yoghurt of kokosyoghurt",
            "kwark":          "Lactosevrije kwark of kokosyoghurt (dik, ongezoet)",
            "slagroom":       "Lactosevrije slagroom of kokosslagroom",
            "ijs":            "Lactosevrij ijs of kokosijs",
            "roomkaas":       "Lactosevrije roomkaas of harde kaas (bijv. parmezaan)",
            "mascarpone":     "Lactosevrije mascarpone",
            "ricotta":        "Lactosevrije ricotta of tofu-ricotta",
            "appel":          "Aardbeien, bosbessen of kiwi",
            "peer":           "Sinaasappel of mandarijn",
            "mango":          "Papaja of ananas in kleine hoeveelheid",
            "watermeloen":    "Cantaloupe of honingmeloen",
            "kers":           "Bosbessen of aardbeien",
            "kersen":         "Bosbessen of aardbeien",
            "pruim":          "Aardbeien of kiwi",
            "pruimen":        "Aardbeien of kiwi",
            "peren":          "Sinaasappel of mandarijn",
            "perzik":         "Sinaasappel of aardbeien",
            "nectarine":      "Sinaasappel of aardbeien",
            "abrikoos":       "Sinaasappel of aardbeien",
            "abrikozen":      "Sinaasappel of aardbeien",
            "braam":          "Aardbeien of frambozen",
            "bramen":         "Aardbeien of frambozen",
            "dadel":          "Een kleine hoeveelheid ahornsiroop voor de zoetheid",
            "honing":         "Ahornsiroop (in kleine hoeveelheid) of rijststroop",
            "agave":          "Ahornsiroop (in kleine hoeveelheid) of rijststroop",
            "agavesiroop":    "Ahornsiroop (in kleine hoeveelheid) of rijststroop",
            "fructose":       "Gewone suiker (in kleine hoeveelheid)",
            "fructosestroop": "Ahornsiroop (in kleine hoeveelheid) of rijststroop",
            "glucose-fructosestroop": "Ahornsiroop (in kleine hoeveelheid) of rijststroop",
            "sorbitol":       "Gewone suiker (in kleine hoeveelheid) of stevia",
            "xylitol":        "Gewone suiker (in kleine hoeveelheid) of stevia",
            "mannitol":       "Gewone suiker (in kleine hoeveelheid) of stevia",
            "maltitol":       "Gewone suiker (in kleine hoeveelheid) of stevia",
            "isomalt":        "Gewone suiker (in kleine hoeveelheid) of stevia",
            "bouillon":       "Zelfgetrokken van wortel, selderij en kruiden (kant-en-klaar: lees het etiket)",
            "fond":           "Zelfgetrokken van wortel, selderij en kruiden (kant-en-klaar: lees het etiket)",
            "soepgroente":    "Zelf gesneden wortel, knolselderij en peterselie",
            "soepgroenten":   "Zelf gesneden wortel, knolselderij en peterselie",
            "pesto":          "Zelfgemaakt van basilicum, olie, pijnboompitten en parmezaan",
            "groene pesto":   "Zelfgemaakt van basilicum, olie, pijnboompitten en parmezaan",
            "rode pesto":     "Zelfgemaakt van basilicum, olie, pijnboompitten en parmezaan",
            "pestosaus":      "Zelfgemaakt van basilicum, olie, pijnboompitten en parmezaan",
            "aioli":          "Mayonaise met knoflookolie",
            "aïoli":          "Mayonaise met knoflookolie",
            "tzatziki":       "Lactosevrije yoghurt met komkommer, dille en knoflookolie",
            "hummus":         "Geroosterde auberginepuree met tahin en citroen",
            "hoemoes":        "Geroosterde auberginepuree met tahin en citroen",
            "houmous":        "Geroosterde auberginepuree met tahin en citroen",
            "cashew":         "Walnoten, pecannoten of pinda's",
            "pistache":       "Walnoten, pecannoten of pinda's",
            "asperge":        "Sperziebonen of courgette",
            "asperges":       "Sperziebonen of courgette",
            "artisjok":       "Courgette of hartjes van palm",
            "spruitjes":      "Broccoli of boerenkool",
            "spruiten":       "Broccoli of boerenkool",
            "savooiekool":    "Chinese kool of paksoi",
            "sugarsnaps":     "Sperziebonen",
            "peultjes":       "Sperziebonen",
            "daslook":        "Verse bieslook",
            "ajuin":          "Verse bieslook",
            # Tarwe: dezelfde vervangers als bij gluten.
            **{k: v for k, v in ALLERGEN_MAP["gluten"]["alt_map"].items()
               if k in _GLUTENGRAAN},
            "bloem":          "Glutenvrije bloem, bijvoorbeeld van rijst of maïs",
            "tarwebloem":     "Glutenvrije bloem, bijvoorbeeld van rijst of maïs",
            "meel":           "Glutenvrij meel, bijvoorbeeld van rijst of maïs",
            "bakmeel":        "Glutenvrij bakmeel",
            "brood":          "Glutenvrij brood",
            "tarwe":          "Rijst, quinoa of haver",
            "rogge":          "Rijst, quinoa of haver",
            "gerst":          "Rijst, quinoa of haver",
            "broodje":        "Glutenvrije broodjes",
            "broodjes":       "Glutenvrije broodjes",
            "deeg":           "Glutenvrij deeg",
            "bladerdeeg":     "Glutenvrij bladerdeeg",
            "pizzadeeg":      "Glutenvrij pizzadeeg",
            "koek":           "Glutenvrije koek",
            "koekje":         "Glutenvrije koekjes",
            "koekjes":        "Glutenvrije koekjes",
            "wafel":          "Rijstwafels",
            "wafels":         "Rijstwafels",
            "wrap":           "Glutenvrije wraps of maïstortilla's",
            "tortilla":       "Maïstortilla's",
            "crackers":       "Rijstwafels of glutenvrije crackers",
            "bouillonblokje":  "Zelfgetrokken van wortel, selderij en kruiden (kant-en-klaar: lees het etiket)",
            "bouillonblokjes": "Zelfgetrokken van wortel, selderij en kruiden (kant-en-klaar: lees het etiket)",
            "bouillontablet":  "Zelfgetrokken van wortel, selderij en kruiden (kant-en-klaar: lees het etiket)",
            "bouillonpoeder":  "Zelfgetrokken van wortel, selderij en kruiden (kant-en-klaar: lees het etiket)",
            "erwten":         "Sperziebonen",
            "doperwten":      "Sperziebonen",
            "doperwtjes":     "Sperziebonen",
            "room":           "Lactosevrije room",
            "zure room":      "Lactosevrije zure room of kokosroom met een scheutje citroensap",
            "kaas":           "Harde kaas (bijv. parmezaan of belegen gouda) of lactosevrije kaas",
            "bonen":          "Geen vaste vervanger bekend; wat past verschilt per persoon",
            "linzen":         "Geen vaste vervanger bekend; wat past verschilt per persoon",
            "kikkererwten":   "Geen vaste vervanger bekend; wat past verschilt per persoon",
        },
        "exceptions": ["kokosmelk", "lactosevrij", "glutenvrij", "glutenvrije",
                       "knoflookolie", "groene bonen", "bloemkoolrijst"],
    },
    "suikervrij": {
        "triggers": _SUIKER + [
            "frisdrank", "limonade", "cola", "vruchtensap", "snoep", "snoepgoed",
            "chocolade", "chocola", "nutella", "jam", "gelei", "hagelslag",
            "marshmallow", "marshmallows", "grenadine",
            "koekje", "koekjes", "cake", "gebak", "speculaas", "ontbijtkoek",
            "ketjap", "kecap", "ketchup", "chilisaus", "hoisin", "hoisinsaus",
            "gecondenseerde melk",
        ],
        # vanillesuiker, dadelstroop, limonadesiroop, melkchocolade
        "heads": _SUIKER_HEADS + ["chocolade", "ketchup"],
        "alt": "Erythritol, stevia of xylitol als zoetstof",
        "alt_map": {
            "suiker":          "Erythritol (1:1 verhouding) of stevia (doseer voorzichtig, is zoeter)",
            "basterdsuiker":   "Erythritol of monkfruit-zoetstof",
            "poedersuiker":    "Fijngemalen erythritol of poederstevia",
            "honing":          "Suikervrije siroop of stevia-druppels",
            "ahornsiroop":     "Suikervrije ahornsiroop of erythritol-siroop",
            "agave":           "Vloeibaar erythritol of stevia-druppels",
            "agavesiroop":     "Suikervrije ahornsiroop of vloeibaar erythritol",
            "chocolade":       "Suikervrije chocolade of cacaopoeder met zoetstof",
            "chocola":         "Suikervrije chocolade of cacaopoeder met zoetstof",
            "hagelslag":       "Suikervrije hagelslag of cacaonibs",
            "ketjap":          "Sojasaus met een beetje zoetstof",
            "kecap":           "Sojasaus met een beetje zoetstof",
            "ketchup":         "Tomatenpuree met azijn en zoetstof",
            "chilisaus":       "Sambal met een beetje zoetstof",
            "hoisin":          "Sojasaus met een beetje zoetstof en vijfkruidenpoeder",
            "hoisinsaus":      "Sojasaus met een beetje zoetstof en vijfkruidenpoeder",
            "gecondenseerde melk": "Ongezoete geëvaporeerde melk met zoetstof",
            "cola":            "Bruiswater met citroen",
            "siroop":          "Suikervrije siroop",
            "nutella":         "Suikervrije hazelnootpasta of pindakaas zonder suiker",
            "jam":             "Suikervrije jam op basis van chia-zaad en stevia",
            "gelei":           "Suikervrije gelei of suikervrije jam",
            "frisdrank":       "Bruiswater met verse citroen of stevia-limonade",
            "limonade":        "Bruiswater met vers fruit of ongezoete kruidenthee",
            "stroop":          "Suikervrije siroop of erythritol-stroop",
            "koekje":          "Suikervrij koekje of rijstwafel",
            "koekjes":         "Suikervrije koekjes of rijstwafels",
            "cake":            "Suikervrije cake met erythritol en amandelmeel",
            "gebak":           "Suikervrij gebak met erythritol",
        },
        "exceptions": ["suikervrij", "suikervrije", "zonder toegevoegde suiker",
                       "stevia", "erythritol", "xylitol"],
    },
    "koosjer": {
        "triggers": _VARKEN + _SCHAALDIEREN + _WEEKDIEREN + [
            # Vis zonder vinnen en schubben
            "paling", "aal", "haai", "haaienvin", "meerval", "pangasius",
            "zeeduivel", "lotte", "rog", "steur", "kaviaar",
            # Andere dieren die niet koosjer zijn
            "konijn", "hazenrug", "hazenpeper", "paardenvlees", "paardenworst",
            "paardenbiefstuk", "paardenrookvlees", "wildzwijn", "everzwijn",
            "wild zwijn", "kikkerbillen",
            "gelatine",
        ],
        # ontbijtspek, beenham, noordzeekrab
        "heads": _VARKEN_HEADS + _SCHAALDIER_HEADS,
        "head_exceptions": _VLEES_HEAD_EXCEPTIONS,
        "head_skip": {"spek": _GEEN_VARKEN, "ham": _GEEN_VARKEN},
        "alt": "Koosjer vlees of plantaardig alternatief",
        "alt_map": {
            "spek":        "Gerookte kalkoen-reepjes of koosjere runderspecialiteit (controleer hechsher)",
            "speklap":     "Gerookte kalkoen-reepjes of koosjere runderspecialiteit (controleer hechsher)",
            "bacon":       "Koosjere runderbacon of kalkoenspek (controleer hechsher)",
            "ham":         "Koosjere kalkoenborstplakken of runderham (controleer hechsher)",
            "worst":       "Koosjere worst van rund of kip (controleer hechsher)",
            "rookworst":   "Runderrookworst (koosjer gecertificeerd) of vegan rookworst",
            "knakworst":   "Koosjere kip- of runderknakworst (controleer hechsher)",
            "garnalen":    "Kosjere vis (bijv. zalm of kabeljauw) of champignons als textuurvervanger",
            "kreeft":      "Kosjere vis (bijv. heilbot of zeebaars) of hartjes van palm",
            "inktvis":     "Hartjes van palm of champignonreepjes (koosjer, zonder schaaldieren)",
            "mossel":      "Champignons in kruidenbouillon of kosjere vis",
            "mosselen":    "Champignons in kruidenbouillon of kosjere vis",
            "gelatine":    "Agar-agar of koosjere gelatine (controleer hechsher)",
            "kroepoek":    "Cassavechips of groentechips",
            "trassi":      "Miso of een scheutje sojasaus voor hartige diepte",
            "terasi":      "Miso of een scheutje sojasaus voor hartige diepte",
            "paling":      "Kosjere vis, bijvoorbeeld gerookte makreel of zalm",
            "aal":         "Kosjere vis, bijvoorbeeld gerookte makreel of zalm",
            "meerval":     "Kosjere vis, bijvoorbeeld kabeljauw of tilapia",
            "pangasius":   "Kosjere vis, bijvoorbeeld kabeljauw of tilapia",
            "zeeduivel":   "Kosjere vis, bijvoorbeeld kabeljauw of heilbot",
            "konijn":      "Kip of kalkoen (koosjer geslacht)",
            "reuzel":      "Plantaardige olie of kippenvet (koosjer)",
        },
        "exceptions": [],
    },
    "whole30": {
        "triggers": _GLUTENGRAAN + _GRAAN_OVERIG + _PEULVRUCHTEN + _ZUIVEL + _SUIKER + _ALCOHOL + [
            # Peulvruchten; sperziebonen en erwten mogen wel.
            "pinda", "pindakaas", "soja", "tofu", "tofoe", "tahoe", "tempeh",
            "edamame", "ketjap", "kecap", "hoisin", "hoisinsaus", "teriyaki",
            # Zoetstoffen mogen ook niet.
            "stevia", "erythritol", "xylitol", "zoetstof", "sucralose", "aspartaam",
        ],
        # paneermeel, kookroom, geitenkaas, vanillesuiker, kidneybonen, kookwijn
        "heads": _GRAAN_HEADS + _ZUIVEL_HEADS + _SUIKER_HEADS + _ALCOHOL_HEADS + ["bonen"],
        "head_exceptions": _ZUIVEL_HEAD_EXCEPTIONS,
        "compound_skip": PLANT_PREFIXES,
        "head_skip": {
            "meel": ("amandel", "kokos", "cassave", "tapioca", "arrowroot", "lijnzaad",
                     "hazelnoot", "noten", "walnoot", "kastanje", "bananen", "zoete",
                     "pompoenpit", "zonnebloem", "sesam", "tijgernoot", "aardappel"),
            "bloem": ("amandel", "kokos", "cassave"),
            **_GRAAN_HEAD_ALLES,
            "noedels": ("konjac", "courgette", "zoete", "kelp"),
            "suiker": (), "stroop": (), "siroop": (),
            "wijn": (), "likeur": (), "bier": ("gember",),
            "bonen": _GEEN_PEULVRUCHT,
        },
        "alt": "Groenten, fruit, vlees, vis, eieren, noten of zaden",
        "alt_map": {
            "rijst":        "Bloemkoolrijst of broccolirijst",
            "basmatirijst": "Bloemkoolrijst of broccolirijst",
            "pasta":        "Courgetti (courgette-slierten) of pompoenspaghetti",
            "spaghetti":    "Courgetti (courgette-slierten) of pompoenspaghetti",
            "macaroni":     "Bloemkoolroosjes of konjac-macaroni",
            "penne":        "Courgette-stukjes of konjac-pasta",
            "fusilli":      "Courgetti of konjac-pasta",
            "rigatoni":     "Courgette-rollen (dikke plakken courgette) of Palmini (harten van palm)",
            "tagliatelle":  "Courgetti of palmini-linten",
            "fettuccine":   "Courgetti of palmini-linten",
            "lasagne":      "Plakken courgette of aubergine als lasagnebladen",
            "lasagnebladen":"Plakken courgette of aubergine als lasagnebladen",
            "melk":         "Volvette kokosmelk (ongezoet) of amandelmelk",
            "room":         "Kokosroom",
            "kaas":         "Voedingsgist voor smaak of cashewkaas",
            "boter":        "Ghee of kokosolie",
            "roomboter":    "Ghee of kokosolie",
            "mozzarella":   "Weglaten of vervangen door cashewcrème (romige textuur zonder zuivel)",
            "parmezaan":    "Voedingsgist of gehakte cashews/walnoten voor hartige diepte",
            "bloem":        "Arrowroot als bindmiddel of amandelmeel voor bakken",
            "meel":         "Arrowroot als bindmiddel of kokosmeel",
            "honing":       "Geen zoetmiddel binnen Whole30; laat weg of zoet met fruit",
            "suiker":       "Gedroogde dadels of rijpe banaan",
            "ahornsiroop":  "Geen zoetmiddel binnen Whole30; laat weg of zoet met fruit",
            "wijn":         "Kippenbouillon of druivensap",
            "paneermeel":   "Amandelmeel of fijngemalen kokos",
            "rijstmeel":    "Cassavemeel of amandelmeel",
            "rijstbloem":   "Cassavemeel of amandelmeel",
            "maismeel":     "Cassavemeel of amandelmeel",
            "maïsmeel":     "Cassavemeel of amandelmeel",
            "rijstnoedels": "Courgetti of slierten van zoete aardappel",
            "noedels":      "Courgetti of slierten van zoete aardappel",
            "mie":          "Courgetti of slierten van zoete aardappel",
            "maizena":      "Arrowroot of tapiocameel",
            "maïzena":      "Arrowroot of tapiocameel",
            "slagroom":     "Kokosroom (opgeklopt)",
            "sojasaus":     "Kokos aminos",
            "ketjap":       "Kokos aminos",
            "kecap":        "Kokos aminos",
            "stevia":       "Geen zoetmiddel binnen Whole30; laat weg of zoet met fruit",
            "erythritol":   "Geen zoetmiddel binnen Whole30; laat weg of zoet met fruit",
            "xylitol":      "Geen zoetmiddel binnen Whole30; laat weg of zoet met fruit",
            "zoetstof":     "Geen zoetmiddel binnen Whole30; laat weg of zoet met fruit",
            "agave":        "Geen zoetmiddel binnen Whole30; laat weg of zoet met fruit",
            "siroop":       "Geen zoetmiddel binnen Whole30; laat weg of zoet met fruit",
            "stroop":       "Geen zoetmiddel binnen Whole30; laat weg of zoet met fruit",
            "bier":         "Bouillon of bruiswater",
        },
        "exceptions": ["ghee", "kokosmelk", "kokosroom", "kokosboter",
                       "amandelmelk", "wijnazijn", "rijstazijn", "groene bonen"],
    },
}

# ── Request / response models ────────────────────────────────────────────────

class AnalyzeRequest(BaseModel):
    url: HttpUrl
    # Ruim boven het aantal keuzes dat bestaat; alles daarboven is geen gewone aanvraag.
    user_allergies: list[str] = Field(max_length=40)
    user_diets: list[str] = Field(default=[], max_length=40)

class IngredientResult(BaseModel):
    original: str
    is_unsafe: bool
    matched_allergen: str | None
    alternative: str | None
    issue_type: str | None = None  # "allergie" | "dieet"
    # Hoeveelheid uit het recept, bijv. "300 g" (None als er geen getal staat)
    quantity: str | None = None
    amount: float | None = None
    unit: str | None = None
    name: str | None = None
    # Hoeveelheid van de vervanger, bijv. "300 g" of "2 el lijnzaad + 6 el water"
    alternative_quantity: str | None = None
    ratio: str | None = None          # bijv. "1 : 1"
    quantity_note: str | None = None  # toelichting, of dat er geen vaste verhouding is
    # Andere gekozen allergieën/diëten waar dit ingrediënt ook onder valt
    also_matched: list[str] = []
    # Gekozen allergieën/diëten waar de vervanger zelf mogelijk niet bij past
    alternative_conflicts: list[str] = []
    conflict_note: str | None = None

class AnalyzeResponse(BaseModel):
    recipe_title: str
    servings: str | None = None
    image: str | None = None  # adres van de receptfoto op de bronsite (og:image), niet gekopieerd
    total_ingredients: int
    unsafe_count: int
    ingredients: list[IngredientResult]

# ── Samengestelde-woorden valse positieven ───────────────────────────────────
# ── Zoekpatronen één keer opbouwen bij het starten ───────────────────────────

ALLERGEN_MAP = {k: compile_mapping(k, v) for k, v in ALLERGEN_MAP.items()}
DIET_MAP     = {k: compile_mapping(k, v) for k, v in DIET_MAP.items()}

# ── Allergen checking ────────────────────────────────────────────────────────

def _normalize(text: str) -> str:
    return text.lower().strip()


_ALL_MAPS = {**ALLERGEN_MAP, **DIET_MAP}


def _get_alternative(trigger: str, mapping: dict) -> str:
    """Returns trigger-specific alt if available, otherwise the generic alt."""
    return mapping.get("alt_map", {}).get(trigger, mapping["alt"])


def alternative_conflicts(alternative: str, categories: list[str]) -> list[str]:
    """Welke van deze allergieën en diëten botsen met de tekst van een vervanger?"""
    normalized = _normalize(alternative)
    return [
        category for category in categories
        if find_trigger(normalized, _ALL_MAPS[category], substitute=True)
    ]


def _conflict_note(conflicts: list[str]) -> str | None:
    if not conflicts:
        return None
    names = conflicts[0] if len(conflicts) == 1 else ", ".join(conflicts[:-1]) + " en " + conflicts[-1]
    return f"Let op: deze vervanger past mogelijk niet bij {names}. Kies een optie die bij al je keuzes past."


def check_ingredient(
    ingredient: str,
    user_allergies: list[str],
    user_diets: list[str] | None = None,
) -> IngredientResult:
    normalized = _normalize(ingredient)
    parsed = parse_ingredient(ingredient)
    quantity = {
        "quantity": parsed.text,
        "amount": parsed.amount,
        "unit": parsed.unit,
        "name": parsed.name,
    }

    # Alle keuzes nalopen, niet stoppen bij de eerste: allergieën gaan voor diëten.
    selected = [
        (category.lower(), mapping_set, issue_type)
        for categories, mapping_set, issue_type in (
            (user_allergies, ALLERGEN_MAP, "allergie"),
            (user_diets or [], DIET_MAP, "dieet"),
        )
        for category in categories
        if category.lower() in mapping_set
    ]
    matches = []
    for category, mapping_set, issue_type in selected:
        trigger = find_trigger(normalized, mapping_set[category])
        if trigger:
            matches.append((category, mapping_set[category], trigger, issue_type))

    if not matches:
        return IngredientResult(
            original=ingredient,
            is_unsafe=False,
            matched_allergen=None,
            alternative=None,
            **quantity,
        )

    category, mapping, trigger, issue_type = matches[0]
    alternative = _get_alternative(trigger, mapping)
    amount = alternative_amount(category, trigger, parsed)
    # De vervanger komt uit de lijst van de eerste treffer; past hij ook bij de rest?
    others = [name for name, _, _ in selected if name != category]
    conflicts = alternative_conflicts(alternative, others)

    return IngredientResult(
        original=ingredient,
        is_unsafe=True,
        matched_allergen=category,
        also_matched=[name for name, _, _, _ in matches[1:]],
        alternative=alternative,
        alternative_conflicts=conflicts,
        conflict_note=_conflict_note(conflicts),
        issue_type=issue_type,
        alternative_quantity=amount.quantity,
        ratio=amount.ratio,
        quantity_note=amount.note,
        **quantity,
    )


# ── Helpers ──────────────────────────────────────────────────────────────────

# Rem op misbruik: per adres een maximum aantal analyses per minuut (RATE_LIMIT_PER_MINUTE, 0 = uit).
# De WordPress-site komt van één adres en heeft zelf al een limiet per bezoeker; vandaar ruim.
_rate_limiter = RateLimiter(int(os.getenv("RATE_LIMIT_PER_MINUTE", "120")))


def _client_ip(request: Request) -> str:
    """Het adres van de aanvrager. Achter de proxy van de hoster staat dat in X-Forwarded-For."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "onbekend"


# ── Endpoint ─────────────────────────────────────────────────────────────────

def recipe_image_url(value: object, page_url: str) -> str | None:
    """Het adres van de receptfoto, of None als het geen gewone http(s)-link is.

    De engine haalt de foto zelf niet op: de browser van de bezoeker laadt hem van de bronsite.
    """
    if not isinstance(value, str) or not value.strip():
        return None
    absolute = urljoin(page_url, value.strip())
    parts = urlsplit(absolute)
    if parts.scheme not in ("http", "https") or not parts.hostname or len(absolute) > 2000:
        return None
    return absolute


@app.post("/analyze", response_model=AnalyzeResponse)
async def analyze_recipe(body: AnalyzeRequest, request: Request):
    url = str(body.url)

    if not _rate_limiter.allow(_client_ip(request)):
        raise HTTPException(status_code=429, detail="Te veel aanvragen. Probeer het over een minuut nog eens.")

    try:
        html = await fetch_html(url, scrapingbee_key=SCRAPINGBEE_API_KEY)
    except FetchError as error:
        raise HTTPException(status_code=error.status, detail=error.message)

    try:
        scraper = scrape_html(html=html, org_url=url, supported_only=False)
    except WebsiteNotImplementedError:
        raise HTTPException(status_code=422, detail="Website wordt niet ondersteund.")
    except NoSchemaFoundInWildMode:
        raise HTTPException(
            status_code=422,
            detail="Kon geen recept-schema vinden op deze pagina.",
        )
    except Exception:  # noqa: BLE001 - de scraper kan van alles gooien
        # Geen technische details naar buiten.
        raise HTTPException(status_code=422, detail="Kon geen recept-schema vinden op deze pagina.")

    try:
        raw_ingredients: list[str] = scraper.ingredients()
    except Exception:  # noqa: BLE001 - de scraper kan van alles gooien
        raise HTTPException(
            status_code=422, detail="Ingrediëntenlijst kon niet worden uitgelezen."
        )

    if not raw_ingredients:
        raise HTTPException(status_code=422, detail="Geen ingrediënten gevonden.")

    try:
        title = scraper.title() or "Onbekend recept"
    except Exception:  # noqa: BLE001 - de scraper kan van alles gooien
        title = "Onbekend recept"

    try:
        servings = scraper.yields() or None
    except Exception:  # noqa: BLE001 - de scraper kan van alles gooien
        servings = None

    try:
        image = recipe_image_url(scraper.image(), url)
    except Exception:  # noqa: BLE001 - de scraper kan van alles gooien
        image = None

    results = [check_ingredient(ing, body.user_allergies, body.user_diets) for ing in raw_ingredients]
    # Bakpapier en taartvormen staan soms tussen de ingrediënten. Een regel waar
    # een allergie of dieet op aanslaat blijft altijd staan.
    results = [r for r in results if r.is_unsafe or not is_equipment(r.name or r.original)]
    unsafe_count = sum(1 for r in results if r.is_unsafe)

    return AnalyzeResponse(
        recipe_title=title,
        servings=servings,
        image=image,
        total_ingredients=len(results),
        unsafe_count=unsafe_count,
        ingredients=results,
    )


@app.get("/allergens")
def list_allergens():
    return {"allergens": list(ALLERGEN_MAP.keys())}


@app.get("/diets")
def list_diets():
    return {"diets": list(DIET_MAP.keys())}
