"""De lijsten per allergie en dieet: wat moet aanslaan en wat juist niet.

Elke regel is een ingrediënt zoals het in een recept staat. Links van de komma
staat wat de tool moet aanstrepen, rechts wat hij met rust moet laten.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from main import check_ingredient

# categorie: (moet aanslaan, mag niet aanslaan)
ALLERGIE = {
 "gluten": ("bloem|tarwebloem|patentbloem|zelfrijzend bakmeel|paneermeel|spaghetti|lasagnebladen|cannelloni|pappardelle|couscous|bulgur|freekeh|farro|kamut|speltmeel|roggebrood|gerst|moutextract|seitan|sojasaus|ketjap manis|hoisinsaus|teriyakisaus|bier|loempiavellen|wontonvellen|taartbodem|lange vingers|tempurabeslag|panko|pizzabodem|beschuit|croissant|soba noedels|mie|tortilla|wraps|bladerdeeg|kruimeldeeg|cake|ontbijtkoek|tarwezemelen|griesmeel|durumtarwe|orzo|gnocchi|matses|crackers|toastjes|stokbrood",
            "bloemkool|rijstbloem|maïzena|aardappelzetmeel|glutenvrije pasta|rijstnoedels|glasnoedels|boekweitmeel|amandelmeel|pastasaus|tomatenpasta|currypasta|rijstwafels|maïstortilla|quinoa|rijst|kikkererwtenmeel|zonnebloempitten|polenta|kokosmeel|mihoen|gebakken ei|zoete aardappel"),
 "lactose": ("melk|volle melk|karnemelk|slagroom|kookroom|crème fraîche|zure room|roomboter|boter|ghee|yoghurt|griekse yoghurt|kwark|geitenkaas|parmezaanse kaas|geraspte kaas|mozzarella|feta|roomkaas|mascarpone|ricotta|vla|ijs|vanille-ijs|melkchocolade|witte chocolade|gecondenseerde melk|melkpoeder|koffiemelk|kruidenboter|kruidenkaas|smeerkaas|hangop|tzatziki|labneh|dulce de leche|boursin|pesto|bechamelsaus|custard|chocolademelk|halloumi|cottage cheese|skyr|zuivelspread|banketbakkersroom",
            "kokosmelk|amandelmelk|havermelk|sojamelk|rijstmelk|kokosroom|pindakaas|cacaoboter|lactosevrije melk|plantaardige boter|vegan kaas|leverkaas|ijsbergsla|ijsblokjes|kokosyoghurt|sojayoghurt|notenboter|amandelpasta|boterbonen|appelmoes|eieren|margarine"),
 "noten": ("pinda's|pindakaas|cashewnoten|walnoten|amandelen|amandelmeel|amandelschaafsel|hazelnoten|pistachenoten|pecannoten|macadamianoten|paranoten|notenmix|gemengde noten|satésaus|pindasaus|marsepein|amandelspijs|banketspijs|spijs|nougat|noga|praliné|nutella|hazelnootpasta|chocoladepasta|frangipane|amaretti|bitterkoekjes|arachideolie|pindaolie|walnootolie|pesto|notenpasta|borrelnoten|baklava|macarons|gado gado saus",
            "nootmuskaat|kokosnoot|kokosmelk|muskaatnoot|pijnboompitten|zonnebloempitten|pompoenpitten|sesamzaad|kastanjes|tijgernoten|water|notenvrije pesto|doperwten"),
 "ei": ("ei|eieren|2 eieren (M)|eidooier|eidooiers|eiwit|eiwitten|eigeel|mayonaise|hollandaisesaus|hollandaise|saus hollandaise|bearnaisesaus|béarnaise|aioli|aïoli|meringue|schuimpjes|advocaat|lemon curd|custard|tartaarsaus|remouladesaus|ravigottesaus|fritessaus|cocktailsaus|lange vingers|macarons|banketbakkersroom|eiermie|brioche|verse pasta|kwarteleitjes|scharreleieren|losgeklopt ei|omelet",
            "eikenbladsla|plantaardig eiwit|eigengemaakte saus|eind|weiland|rijst|vegan mayonaise|aquafaba|eiland|geitenkaas|kleine aubergine|reis|meiraap"),
 "soja": ("sojasaus|ketjap|tofu|tempeh|edamame|miso|sojamelk|sojabonen|sojaolie|sojalecithine|tahoe|teriyakisaus|tamari|hoisinsaus|zwarte bonensaus|gochujang|ponzu|sojayoghurt|shoyu|natto",
          "taugé|kikkererwten|kokos aminos|sperziebonen|linzen"),
 "vis": ("zalm|zalmfilet|gerookte zalm|wilde zalm|kabeljauw|kabeljauwfilet|tonijn|tonijn uit blik|ansjovis|ansjovisjes|sardientjes|sardines|haring|maatjesharing|makreel|gerookte makreel|forel|regenboogforel|zeebaars|wolfsbaars|snoekbaars|witvis|stokvis|vissaus|visbouillon|visfond|worcestersaus|worcestershiresaus|kaviaar|viskuit|surimi|dashi|bonitovlokken|paling|schol|tilapia|pangasiusfilet|caesardressing|taramasalata|kibbeling|tongfilet|zeeduivel|koolvis|schelvis|heilbot",
         "inktvis|pijlinktvis|boter|roggebrood|aalbessen|postelein|botersla|visvrije saus|garnalen|mosselen|lengte|kip"),
 "schaaldieren": ("garnalen|garnaal|garnaaltjes|hollandse garnalen|gamba's|kreeft|krab|krabsticks|langoustines|scampi's|rivierkreeftjes|kroepoek|trassi|garnalenpasta|zeevruchten|fruits de mer|prawns|shrimps|lobster|kreeftensoep|noordzeekrab",
                  "inktvis|mosselen|zalm|krabbetjes|kip"),
 "weekdieren": ("inktvis|pijlinktvis|inktvisringen|calamari|calamares|octopus|mosselen|oesters|oestersaus|sint-jakobsschelpen|sint jakobsschelpen|coquilles|kokkels|vongole|venusschelpen|escargots|slakken|wulken|zeevruchten|fruits de mer|sepia|scheermessen|mesheften",
                "oesterzwam|oesterzwammen|garnalen|zalm|slaolie|sla"),
 "selderij": ("selderij|bleekselderij|knolselderij|bladselderij|selderie|bleekselderie|knolselderie|selderijzout|groentebouillon|bouillonblokje|kippenbouillon|soepgroenten|mirepoix",
              "peterselie|venkel|lavas|pastinaak|wortel"),
 "mosterd": ("mosterd|dijonmosterd|grove mosterd|mosterdzaad|mosterdpoeder|honing-mosterdsaus|piccalilly|mayonaise|fritessaus|vinaigrette|kerriepoeder|augurken|mosterdblad|tartaarsaus|remouladesaus",
             "mierikswortel|wasabi|ketjap|kip|peper"),
 "sesam": ("sesamzaad|sesamzaadjes|sesamolie|tahin|tahini|tahina|hummus|hoemoes|houmous|baba ganoush|za'atar|zaatar|dukkah|furikake|gomasio|halva|sesampasta",
           "zonnebloempitten|maanzaad|lijnzaad|olijfolie"),
 "lupine": ("lupine|lupinemeel|lupinebonen|lupinebloem", "linzen|kikkererwten"),
 "sulfiet": ("witte wijn|rode wijn|wijn|witte wijnazijn|rode wijnazijn|balsamicoazijn|balsamico|aceto balsamico|port|sherry|marsala|madeira|champagne|prosecco|cider|gedroogde abrikozen|rozijnen|krenten|sultana's|gedroogde vijgen|gedroogde pruimen|gedroogd fruit|gedroogde vruchten|tutti frutti|sukade|gekonfijte kersen|vermout",
             "wijnsteenbakpoeder|verse abrikozen|druiven|azijn|appelazijn|sulfietvrije rozijnen|water"),
 "paprika": ("paprika|rode paprika|puntpaprika|paprikapoeder|gerookt paprikapoeder|chilipeper|rode peper|spaanse peper|chilivlokken|chilipoeder|cayennepeper|jalapeño|jalapeno|chipotle|sambal|sriracha|harissa|tabasco|ajvar|gochujang|chilisaus|zoete chilisaus|pimentón|lombok|rawit|peperoncino|chorizo|piment|rode pepers|groene peper",
             "zwarte peper|witte peper|peperkorrels|courgette|tomaat|peper en zout|versgemalen peper|pepermunt|peperkoek|roze peper|szechuanpeper"),
 "ui": ("ui|uien|rode ui|uitje|sjalot|sjalotjes|bosui|bosuitjes|lente-ui|prei|zilveruitjes|gebakken uitjes|uienpoeder|uienringen|ajuin|soepgroenten|groentebouillon|bouillonblokje|kippenfond|kalfsfond|pesto",
        "bieslook|uit blik|uitgelekt|ruim water|knoflook|tuinkruiden|bloemkool|buik|kruidenbuiltje|fruit|uitgeperst sap"),
 "knoflook": ("knoflook|teentje knoflook|knoflooktenen|knoflookpoeder|aioli|aïoli|pesto|tzatziki|kruidenboter|hummus|harissa|sriracha|chimichurri|currypasta|rode currypasta|kerriepasta|daslook|knoflooksaus|toum",
              "ui|bieslook|gember|asafoetida|olie"),
}
DIEET = {
 "vegetarisch": ("kipfilet|ontbijtspek|rookspek|katenspek|spekjes|beenham|hamlappen|rauwe ham|parmaham|rundergehakt|kipgehakt|half-om-half gehakt|gehakt|varkenshaas|ossenhaas|biefstuk|rookworst|ossenworst|kippenbouillon|runderbouillon|kalfsfond|kippenfond|visbouillon|gelatine|gelatineblaadjes|worcestersaus|oestersaus|vissaus|ansjovis|garnalen|kroepoek|trassi|zalmfilet|tonijn|reuzel|ganzenvet|saucijzenbroodje|shoarmavlees|kipdijfilet|maiskip|scharrelkip|lamsrack|hertenbiefstuk|chorizo|salami|bacon|pancetta|mosselen|inktvis|bitterballen|filet americain|rundvlees|stooflappen|speklapjes|casselerrib|cervelaat|leverpastei|kalkoenfilet|eendenborst",
                 "boterham|boterhammen|fijngehakte peterselie|grofgehakte walnoten|fijngehakt|geitenkaas|kippenei|eieren|vegetarisch gehakt|vegan kipstukken|plantaardig gehakt|bloemkool|nootmuskaat|groentebouillon|hamburgerbroodjes|kerstomaten|wilde rijst|hartige taart|oesterzwammen|reepjes paprika|kopje water|postelein|vleestomaat|vleestomaten|kidneybonen|lamsoren|grahamcrackers|champignons|zonder vlees|jackfruit|tofu|rookkaas|agar-agar"),
 "vegan": ("melk|boter|eieren|honing|gelatine|kipfilet|mayonaise|parmezaanse kaas|pesto|yoghurt|slagroom|ontbijtspek|ghee|roomkaas|vissaus|oestersaus|kwark|geitenkaas|eigeel|karnemelk|reuzel|bijenwas",
           "kokosmelk|havermelk|sojamelk|amandelmelk|pindakaas|plantaardige boter|vegan mayonaise|agavesiroop|tofu|cacaoboter|notenboter|vegan kaas|sojayoghurt|kokosyoghurt|boterbonen|ahornsiroop"),
 "keto": ("suiker|basterdsuiker|vanillesuiker|kokosbloesemsuiker|honing|ahornsiroop|agavesiroop|stroop|aardappelen|zoete aardappel|friet|pasta|spaghetti|rijst|basmatirijst|rijstnoedels|mie|brood|paneermeel|bloem|tarwebloem|rijstmeel|maïzena|maizena|aardappelzetmeel|havermout|couscous|quinoa|mais|maïskorrels|banaan|bananen|druiven|mango|ananas|dadels|rozijnen|kidneybonen|witte bonen|bruine bonen|linzen|kikkererwten|crackers|tortilla's|wraps|pizzadeeg|bladerdeeg|gnocchi|polenta|appelsap|sinaasappelsap|jam|ketjap manis|muesli|granola",
          "bloemkool|bloemkoolrijst|amandelmeel|kokosmeel|sperziebonen|maisolie|rijstazijn|kip|boter|slagroom|avocado|courgette|olijfolie|eieren|spek|kaas|zonnebloempitten|lijnzaadmeel|erythritol|stevia|suikervrije siroop|kokosolie|broccoli|spinazie|zalm|notenpasta|cacaobonen|koffiebonen|vanilleboon"),
 "halal": ("spek|ontbijtspek|spekjes|ham|beenham|parmaham|bacon|pancetta|varkenshaas|varkensgehakt|rookworst|chorizo|salami|reuzel|witte wijn|rode wijn|kookwijn|rijstwijn|bier|rum|cognac|mirin|sake|gelatine|likeur|sinaasappellikeur|amaretto|port|sherry|marsala|speklapjes|hamlappen|casselerrib|half-om-half gehakt|whisky|wodka|bourbon|grand marnier|cointreau|pulled pork|spareribs|guanciale|mortadella|lardo|cervelaat|saucijsjes",
           "boterham|boterhammen|kipfilet|rundergehakt|gemberbier|portobello|portie rijst|porties|halal rookworst|kalkoenham|kippenham|runderworst|kipworst|alcoholvrije wijn|alcoholvrij bier|agar-agar|druivensap|ginger ale|gingerbread|gember|rumpsteak|lamsgehakt|geitenkaas|grahamcrackers|wortel|kalkoenspek|runderspek|wijnsteenbakpoeder"),
 "koosjer": ("spek|ontbijtspek|ham|bacon|varkenshaas|garnalen|kreeft|krab|mosselen|oesters|inktvis|calamari|paling|gelatine|konijn|kroepoek|oestersaus|zeevruchten|kokkels|scampi's|chorizo|reuzel|zeeduivel|meerval|pangasiusfilet|haaienvinnen|slakken|escargots|octopus|coquilles|parmaham|casselerrib|trassi|paardenvlees|hazenpeper|sint-jakobsschelpen",
             "boterham|zalm|kabeljauw|kipfilet|rundergehakt|koosjere worst|oesterzwammen|ossenhaas|aalbessen|agar-agar|kalkoenham|tonijn|haring"),
 "paleo": ("tarwebloem|bloem|meel|paneermeel|brood|pasta|spaghetti|rijst|couscous|bulgur|haver|havermout|mais|maïs|maïzena|quinoa|witte bonen|kidneybonen|linzen|kikkererwten|pinda's|pindakaas|sojasaus|tofu|melk|slagroom|kookroom|kaas|geitenkaas|yoghurt|kwark|boter|roomboter|crème fraîche|mozzarella|suiker|basterdsuiker|vanillesuiker|glucosestroop|aardappelen|doperwten|ketjap|bier",
           "zoete aardappel|kokosmelk|amandelmelk|kokosroom|ghee|honing|ahornsiroop|sperziebonen|amandelmeel|kokosmeel|cassavemeel|kip|zalm|eieren|walnoten|olijfolie|kokosolie|bloemkool|bloemkoolrijst|cacaoboter|notenboter|kokosyoghurt|dadels|pompoen"),
 "fodmap": ("ui|rode ui|uien|sjalotjes|knoflook|teentje knoflook|knoflookpoeder|uienpoeder|prei|tarwebloem|bloem|zelfrijzend bakmeel|paneermeel|spaghetti|lasagnebladen|pasta|macaroni|brood|stokbrood|couscous|bulgur|roggebrood|speltmeel|gerst|crackers|beschuit|bladerdeeg|pizzadeeg|tortilla's|wraps|mie|noedels|gnocchi|witte bonen|kidneybonen|bruine bonen|linzen|kikkererwten|hummus|doperwten|melk|volle melk|karnemelk|koffiemelk|yoghurt|kwark|vla|ijs|slagroom|roomkaas|mascarpone|ricotta|zure room|cottage cheese|gecondenseerde melk|appel|appels|appelmoes|appelsap|appelstroop|peer|peren|mango|watermeloen|kersen|pruimen|perzik|perziken|nectarine|abrikoos|abrikozen|vijgen|bramen|dadels|honing|agavesiroop|fructosestroop|champignons|kastanjechampignons|paddenstoelen|portobello|shiitake|bloemkool|avocado|asperges|artisjokharten|spruitjes|sugarsnaps|peultjes|cashewnoten|pistachenoten|sorbitol|xylitol|inuline|groentebouillon|bouillonblokje|kippenbouillon|pesto|aioli|tzatziki|rundvleesbouillonblokje|savooiekool",
            "bieslook|wortel|courgette|rijst|aardappelen|glutenvrije pasta|glutenvrij brood|rijstnoedels|rijstmeel|maïzena|lactosevrije melk|lactosevrije yoghurt|kokosmelk|amandelmelk|harde kaas|parmezaanse kaas|cheddar|boter|roomboter|eieren|kip|zalm|tomaten|pruimtomaten|kerstomaten|honingtomaten|honingmeloen|appelazijn|appelciderazijn|sinaasappel|aardbeien|bosbessen|kiwi|oesterzwammen|spinazie|sperziebonen|haricots verts|koffiebonen|cacaobonen|vanilleboon|quinoa|havermout|ahornsiroop|suiker|olijfolie|knoflookolie|aardappelzetmeel|polenta|peper|uit blik|ijsbergsla|ijsblokjes|pindakaas|walnoten|komkommer|paprika|aubergine|broccoli|feta|brie|zonder ui|boekweitmeel|druiven|ananas|citroen|banaan|gember"),
 "suikervrij": ("suiker|basterdsuiker|vanillesuiker|poedersuiker|geleisuiker|kokosbloesemsuiker|palmsuiker|honing|ahornsiroop|agavesiroop|dadelstroop|rijststroop|appelstroop|schenkstroop|glucosestroop|jam|chocolade|melkchocolade|pure chocolade|hagelslag|ketjap manis|ketchup|zoete chilisaus|limonadesiroop|grenadine|marshmallows|nutella|gecondenseerde melk|frisdrank|cola|speculaas|ontbijtkoek|koekjes",
                "suikervrije jam|stevia|erythritol|xylitol|suikervrije chocolade|zout|suikermaïs|bloem|melk|boter|kaneel|vanille-extract|suikererwten|cacaopoeder|sugarsnaps"),
 "whole30": ("tarwebloem|bloem|meel|paneermeel|brood|pasta|rijst|rijstnoedels|mais|maïzena|quinoa|havermout|couscous|witte bonen|kidneybonen|linzen|kikkererwten|pinda's|pindakaas|sojasaus|tofu|edamame|melk|slagroom|kookroom|kaas|geitenkaas|yoghurt|kwark|boter|roomboter|crème fraîche|mozzarella|feta|suiker|vanillesuiker|honing|ahornsiroop|agavesiroop|kokosbloesemsuiker|stevia|erythritol|dadelstroop|witte wijn|rode wijn|bier|rum|cognac|likeur|port|sherry|wodka|ketjap|ijs",
             "ghee|kokosmelk|amandelmelk|kokosroom|sperziebonen|doperwten|sugarsnaps|peultjes|spliterwten|aardappelen|zoete aardappel|witte wijnazijn|rode wijnazijn|balsamicoazijn|rijstazijn|appelazijn|kip|zalm|eieren|walnoten|olijfolie|dadels|sinaasappelsap|amandelmeel|kokosmeel|cassavemeel|arrowroot|aardappelzetmeel|tapiocameel|bloemkool|bloemkoolrijst|kokos aminos|cacaoboter|notenboter|kokosolie|koffiebonen|vanilleboon|mosterd"),
}


def _cases(table, expected_index):
    for category, lists in table.items():
        for ingredient in lists[expected_index].split("|"):
            yield category, ingredient


def _check(table, category, ingredient):
    allergies = [category] if table is ALLERGIE else []
    diets = [category] if table is DIEET else []
    return check_ingredient("100 g " + ingredient, allergies, diets).is_unsafe


@pytest.mark.parametrize(("category", "ingredient"), list(_cases(ALLERGIE, 0)))
def test_allergie_slaat_aan(category, ingredient):
    assert _check(ALLERGIE, category, ingredient)


@pytest.mark.parametrize(("category", "ingredient"), list(_cases(ALLERGIE, 1)))
def test_allergie_slaat_niet_aan(category, ingredient):
    assert not _check(ALLERGIE, category, ingredient)


@pytest.mark.parametrize(("category", "ingredient"), list(_cases(DIEET, 0)))
def test_dieet_slaat_aan(category, ingredient):
    assert _check(DIEET, category, ingredient)


@pytest.mark.parametrize(("category", "ingredient"), list(_cases(DIEET, 1)))
def test_dieet_slaat_niet_aan(category, ingredient):
    assert not _check(DIEET, category, ingredient)


def test_fodmap_vervanger_voor_tarwe_is_glutenvrij():
    result = check_ingredient("300 gr spaghetti", [], ["fodmap"])
    assert result.is_unsafe
    assert "Glutenvrije" in result.alternative


def test_fodmap_laat_glutenvrije_pasta_met_rust():
    assert not check_ingredient("300 g glutenvrije pasta", [], ["fodmap"]).is_unsafe


def test_sesambrood_is_niet_glutenvrij():
    assert check_ingredient("4 sneetjes sesambrood", ["gluten"], []).is_unsafe
    assert not check_ingredient("4 sneetjes rijstbrood", ["gluten"], []).is_unsafe


def test_whole30_staat_azijn_van_wijn_toe():
    assert not check_ingredient("1 el rode wijnazijn", [], ["whole30"]).is_unsafe
    assert check_ingredient("100 ml rode wijn", [], ["whole30"]).is_unsafe
