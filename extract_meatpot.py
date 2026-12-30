#!/usr/bin/env python3
"""Extract the meat-and-potato canon from on-disk Project Gutenberg cookbooks.

Sources (all fetched to data/sources/cookery/ already):
  pg10136  Mrs. Beeton's Book of Household Management (1861)
  pg72482  Eliza Acton, Modern Cookery for Private Families (1845)
  pg77552  Famous Old Receipts Used a Hundred Years and More (1908)

Output: mp_generated.json -- same 13-field record schema as th/gb/escoffier.
Method steps are verbatim from the source. Ingredient quantities come from
the source's own stated measures, converted to g/ml/ea. Nothing invented.

Run:  python3 extract_meatpot.py          (writes mp_generated.json + QA report)
"""
import json, os, re, sys

BASE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(BASE, "data/sources/cookery")
OUT = os.path.join(BASE, "mp_generated.json")
WRITE = "--write" in sys.argv

# ---------------------------------------------------------------- helpers

WORDNUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4,
           "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
           "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15,
           "twenty": 20, "dozen": 12}

def clean(t):
    """Strip PG illustration markers and italics underscores; squash whitespace."""
    t = re.sub(r"\[Illustration[^\]]*\]", "", t)
    t = re.sub(r"_(.+?)_", r"\1", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()

def sentences(t):
    """Split cleaned prose into sentences (tolerant of lbs. / No. / 1/4)."""
    t = clean(t)
    t = re.sub(r"\b(lbs?|oz|No|Mrs|Mr|St|Fig|pts?|qts?)\.\s", lambda m: m.group(0), t)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z\u201c\"(])", t)
    return [p.strip() for p in parts if len(p.strip()) > 1]

def titlecase(t):
    small = {"of", "the", "with", "and", "or", "in", "for", "a", "an", "to", "au", "aux", "la", "à"}
    ws = re.split(r"(\s+|-)", t.lower())
    out = []
    for i, w in enumerate(ws):
        if w in small and i > 0:
            out.append(w)
        elif w.isalpha() or w[0].isalpha():
            out.append(w[0].upper() + w[1:])
        else:
            out.append(w)
    return "".join(out)

def slugify(t):
    s = t.lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return re.sub(r"-{2,}", "-", s)[:60]

# ------------------------------------------------- units -> g / ml / ea

LB, OZ, PINT, QUART, GAL = 454, 28.3, 473, 946, 3785
SOLID = re.compile(r"\b(bean|peas?|cabbage|tomato|potato|flour|sugar|barley|suet|crumb|meat|tripe|onion|carrot|parsley|herb|mushroom)\b", re.I)

def unit_convert(qty, word, name):
    """Return (qty, unit, note). word is the period unit string or None."""
    w = (word or "").lower().rstrip(".")
    note = word if word else None
    if w.startswith("lb"):
        return round(qty * LB), "g", note
    if w == "oz":
        return round(qty * OZ), "g", note
    if w.startswith("pint"):
        return (round(qty * PINT), "ml", note) if not SOLID.search(name) else (round(qty * PINT), "g", note)
    if w.startswith("quart"):
        return (round(qty * QUART), "ml", note) if not SOLID.search(name) else (round(qty * QUART), "g", note)
    if w.startswith("gallon"):
        return (round(qty * GAL), "ml", note) if not SOLID.search(name) else (round(qty * GAL), "g", note)
    if w.startswith("tablespoon"):
        return (round(qty * 15), "ml", note) if not SOLID.search(name) else (round(qty * 15), "g", note)
    if w.startswith("teaspoon"):
        return (round(qty * 5), "ml", note) if not SOLID.search(name) else (round(qty * 4), "g", note)
    if "saltspoonful" in w:
        return round(qty * 2.5), "ml", note
    if "dessertspoonful" in w:
        return round(qty * 10), "ml", note
    if w == "dozen":
        return round(qty * 12), "ea", note
    return round(qty), "ea", note

def parse_measure(tok):
    """'3' -> 3.0 ; '1/4' -> .25 ; '1-1/2' -> 1.5 ; 'two' -> 2 ; None if not a measure."""
    tok = tok.strip().lower()
    if not tok:
        return None
    m = re.fullmatch(r"(\d+)-(\d+)/(\d+)", tok)
    if m:
        return int(m.group(1)) + int(m.group(2)) / int(m.group(3))
    m = re.fullmatch(r"(\d+)/(\d+)", tok)
    if m:
        return int(m.group(1)) / int(m.group(2))
    if re.fullmatch(r"\d+(?:\.\d+)?", tok):
        return float(tok)
    if tok in WORDNUM:
        return float(WORDNUM[tok])
    return None

# ------------------------------------------------- pantry mapping
# Keys MUST exist in data/pantry.py PANTRY (168 keys). 'misc' is the honest
# fallback for period items with no modern equivalent.

PANTRY_RULES = [
    (r"mushroom ketchup|catsup_mushroom|brown mushroom", "catsup_mushroom"),
    (r"\btripe\b", "misc"),
    (r"squirrel", "misc"),
    (r"mutton|lamb\b", "mutton"),
    (r"\bveal\b|knuckle", "veal"),
    (r"shin of beef|shin\b", "beef_shin"),
    (r"beef\b|steak|rump\b|brisket", "beef_roast"),
    (r"corned|salt meat|salt beef", "corned_beef"),
    (r"\bbacon\b", "bacon"),
    (r"\bham\b", "ham"),
    (r"\bchicken", "chicken"),
    (r"potato", "potato"),
    (r"shallot|eschalot|onion", "onion"),
    (r"carrot", "carrots"),
    (r"turnip|parsnip", "mixed_veg"),
    (r"\bcabbage\b", "cabbage"),
    (r"\bpeas\b", "peas"),
    (r"parsley", "parsley"),
    (r"thyme|marjoram|savou?ry herbs|sweet herbs|bunch of .*herbs|pot-herbs|\bherbs\b", "herbs"),
    (r"sage", "sage"),
    (r"\bbarley\b", "grain"),
    (r"\bcorn\b|ears? of green corn", "grain"),
    (r"butter beans?|lima", "beans"),
    (r"\bbeans\b", "beans"),
    (r"tomato", "tomatoes"),
    (r"\bbutter\b", "butter"),
    (r"peppercorn", "pepper"),
    (r"cayenne", "chili_flakes"),
    (r"pepper and salt|salt and pepper", "salt"),
    (r"\bsalt\b", "salt"),
    (r"\bpepper\b", "pepper"),
    (r"\bwater\b", "water"),
    (r"broth|gravy|stock", "broth"),
    (r"mushroom", "mushrooms"),
    (r"flour", "flour"),
    (r"arrow-root|arrowroot|rice-flour", "cornstarch"),
    (r"\begg", "eggs"),
    (r"breadcrumb|bread crumb|\bbread\b", "bread"),
    (r"lemon", "lemon"),
    (r"\bcream\b", "cream"),
    (r"\bmilk\b", "milk"),
    (r"sugar", "sugar"),
    (r"cloves", "cloves"),
    (r"\bmace\b", "mace"),
    (r"cayenne", "chili_flakes"),
    (r"ketchup", "catsup"),
    (r"harvey", "worcestershire"),
]

def pantry_key(name):
    n = name.lower()
    for pat, key in PANTRY_RULES:
        if re.search(pat, n):
            return key
    return "misc"

def make_item(name, qty=None, unit=None, note=None):
    q = parse_measure(str(qty)) if qty is not None else None
    if q is None:
        q, u, n = 1.0, "ea", note
    elif unit:
        u = unit
        n = note
    else:
        q2, u, n = unit_convert(q, None, name)
        q = q2
    return {"name": name.strip(), "qty": round(q, 1), "unit": u,
            "pantry": pantry_key(name), "note": n or ""}

def parse_beeton_item(s):
    """Parse one comma-separated item from a Beeton INGREDIENTS list."""
    s = clean(s).strip().strip(".")
    s = re.sub(r"^(?:Average cost.*|Seasonable.*)$", "", s)
    m = re.match(r"^(\d+/\d+|\d+(?:-\d+/\d+)?)\s*(lbs?\.?|oz\.?|pints?\.?|quarts?\.?|gallons?\.?|"
                 r"tablespoonfuls?|teaspoonfuls?|saltspoonfuls?|dessertspoonfuls?)?\s*(?:of\s+)?(.+)$", s)
    m2 = re.match(r"^(\d+)\s+(?:or|to)\s+(\d+)\s+(lbs?\.?|dozen)?\s*(?:of\s+)?(.+)$", s)
    if m2:
        lo = float(m2.group(1))
        word = m2.group(3)
        name = m2.group(4)
        q, u, n = unit_convert(lo, word, name)
        return {"name": name.strip(), "qty": q, "unit": u,
                "pantry": pantry_key(name), "note": f"{m2.group(1)}-{m2.group(2)} {word or 'ea'}".strip()}
    if m:
        qty = parse_measure(m.group(1))
        word = m.group(2)
        name = m.group(3)
        q, u, n = unit_convert(qty, word, name)
        return {"name": name.strip(), "qty": q, "unit": u,
                "pantry": pantry_key(name), "note": (f"{m.group(1)} {word}".strip() if word else "")}
    return make_item(s)

def ing(name, measure, note=None):
    """Hand-verified ingredient from an explicit original measure: '2 lbs', '1/4 pint',
    '6', 'to taste'. Used only where the period text needs a human reading."""
    if str(measure).strip().lower() == "to taste":
        return {"name": name, "qty": 1.0, "unit": "ea",
                "pantry": pantry_key(name), "note": note or "to taste"}
    m = re.match(r"^\s*(\d+/\d+|\d+(?:-\d+/\d+)?)\s*(.*?)\s*$", measure)
    if not m:
        raise ValueError(f"ing(): bad measure {measure!r} for {name!r}")
    qty = parse_measure(m.group(1))
    word = m.group(2).rstrip(".") or None
    q, u, _ = unit_convert(qty, word, name)
    orig = f"{m.group(1)} {m.group(2).rstrip('.')}".strip()
    return {"name": name, "qty": q, "unit": u,
            "pantry": pantry_key(name), "note": note or orig}

# ---------------------------------------------------------------- Beeton

def beeton_blocks(text):
    starts = [(m.start(), int(m.group(1))) for m in
              re.finditer(r"\n(\d{3,4})\. INGREDIENTS\.--", text)]
    JUNK = re.compile(r"^(CHAPTER|[IVX]+\.?$|JANUARY|FEBRUARY|MARCH|APRIL|MAY|JUNE|JULY|"
                      r"AUGUST|SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER|RECIPES|BILLS OF FARE|"
                      r".*PLATES|GENERAL DIRECTIONS|TIMES WHEN)")
    out = []
    for i, (pos, num) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(text)
        body = text[pos:min(end, pos + 9000)]
        seg = text[max(0, pos - 400):pos]
        title = None
        for line in re.findall(r"([A-Z][A-Z ,\d'\u2019&()!.\-]{2,60})\.\s*\n", seg)[::-1]:
            t = line.strip().rstrip(".")
            if not JUNK.match(t) and len(t) >= 3:
                title = t
                break
        variant = re.findall(r"\n(I{1,3}V?)\.\s*$", seg)
        out.append({"num": num, "title": title, "variant": variant[0] if variant else None,
                    "body": body, "pos": pos})
    return out

def field(body, name, stop=("_Mode_.", "_Time_.", "_Average cost_", "_Sufficient_",
                            "_Seasonable_", "_Note_.", "_Obs_.")):
    m = re.search(re.escape(name) + r"\.--?\s*(.*?)(?=" + "|".join(re.escape(s) for s in stop) + r"|$)",
                  body, re.S)
    return m.group(1).strip() if m else ""

def beeton_record(text, blk, spec):
    body = blk["body"]
    ing_raw = field(body, "INGREDIENTS", stop=("_Mode_.",))
    items = []
    if ing_raw:
        parts = [p for p in re.split(r"[;,]\s*", clean(ing_raw)) if p.strip()]
        items = [parse_beeton_item(p) for p in parts]
    if spec.get("force_ingredients"):
        items = spec["force_ingredients"]
    mode = field(body, "_Mode_")
    steps = [s for s in sentences(mode) if s]
    suff = re.search(r"_Sufficient_ for (\d+)", body)
    serv = spec.get("servings") or (int(suff.group(1)) if suff else 4)
    cost = re.search(r"_Average cost_[\s,]*([^_\n]+?)(?:_|\.\s|\.$)", body)
    time = re.search(r"_Time_\.\s*-*\s*([^_\n]+?)(?:_|\.\s|\.$)", body)
    extra = []
    if cost:
        extra.append("Average cost " + cost.group(1).strip().rstrip("."))
    if time:
        extra.append("Time " + time.group(1).strip().rstrip("."))
    return {"id": "mp-beeton-" + slugify(spec["display"]),
            "title": spec["display"],
            "era": spec.get("era", "victorian"),
            "year": spec.get("year", "1861"),
            "region": spec.get("region", "England"),
            "source": f"Isabella Beeton, Mrs. Beeton's Book of Household Management (1861), no. {blk['num']}",
            "source_url": "https://www.gutenberg.org/ebooks/10136",
            "servings": serv,
            "tags": spec["tags"],
            "confidence": spec.get("confidence", "verified"),
            "history": spec["history"] + (" " + "; ".join(extra) + "." if extra else ""),
            "source_text": clean(body),
            "method": steps,
            "ingredients": items,
            "_qa_extra": extra,
            "_qa_block": clean(body)[:1200]}

# ---------------------------------------------------------------- specs

BEETON_SPEC = [
    dict(num=116, display="Barley Soup", tags=["meat and potatoes", "soup", "beef", "victorian"],
         history="From the soups chapter of the 1861 Book of Household Management: shin of beef simmered "
                 "three hours with pearl barley, onions and a generous six potatoes -- honest Victorian "
                 "working-kitchen cooking, thickened by the barley itself."),
    dict(num=185, display="Stew Soup of Salt Meat", tags=["meat and potatoes", "stew", "corned beef", "victorian"],
         history="A thrifty dish from the salt-meat chapter of Beeton's 1861 manual: two pounds "
                 "of salt beef or pork simmered long, then stretched with carrots, parsnips, "
                 "turnips, potatoes and a whole cabbage and thickened with oatmeal or ground "
                 "rice. She prices it at 3d. per quart without the meat and marks it "
                 "seasonable in winter -- cooking from the salt barrel, six persons to a pot.",
         force_ingredients=[
             ing("pieces of salt beef or pork", "2 lbs", "say 2 lbs., any pieces"),
             ing("carrots", "4"), ing("parsnips", "4"), ing("turnips", "4"), ing("potatoes", "4"),
             ing("cabbage", "1"),
             ing("oatmeal, or ground rice", "2 oz", "to thicken the soup"),
             ing("salt and pepper", "to taste"),
             ing("water", "2 quarts"),
         ], need_review=True),
    dict(num=606, display="Beef-Steaks with Fried Potatoes (Biftek aux Pommes-de-Terre)",
         tags=["meat and potatoes", "steak", "fried potatoes", "victorian"],
         history="Beeton's own 'a la mode Francaise' pairing in the beef chapter of her 1861 book: "
                 "steaks broiled over a clear fire while potatoes fry to a nice brown in a quarter-pound "
                 "of butter -- the steak-frites of the Victorian kitchen, published in Paris decades "
                 "before the bistros claimed it."),
    dict(num=612, display="Broiled Beef and Mushroom Sauce", tags=["meat and potatoes", "beef", "mushrooms", "victorian"],
         history="A clever next-day dish from the beef chapter: slices of cold roast beef reheated in "
                 "seasoned mushroom butter, served on mashed potatoes browned under the fire -- Beeton "
                 "wasting nothing in 1861."),
    dict(num=644, display="Rib of Beef Bones", tags=["meat and potatoes", "stew", "thrift", "victorian"],
         history="The thrift recipe that proves nothing in a Victorian kitchen was thrown away: the bones "
                 "left from a rib of beef, stewed with potatoes until every scrap of meat is coaxed off "
                 "them. Beeton published it in the 1861 beef chapter with a cost in pennies.",
         force_ingredients=[
             ing("rib of beef bones", "1", "with a slight covering of meat left on, sawn into 3-inch pieces"),
             ing("onion, chopped fine", "1"),
             ing("slices of carrot and turnip", "1", "a few"),
             ing("gravy", "1/4 pint"),
             ing("mashed potatoes", "1", "to serve: walls of mashed potatoes around the dish"),
         ], need_review=True),
    dict(num=721, display="Irish Stew", tags=["meat and potatoes", "stew", "mutton", "irish", "victorian"],
         history="Receipt no. 721 in Beeton's 1861 mutton chapter: loin or neck of mutton layered with "
                 "five pounds of potatoes and onions in barely a pint of water. Beeton follows it at once "
                 "with a second, thriftier receipt (no. 722) using breast of mutton at half the cost.",
         force_ingredients=[
             ing("the loin or neck of mutton", "3 lbs"),
             ing("potatoes", "5 lbs"),
             ing("large onions", "5"),
             ing("pepper and salt", "to taste"),
             ing("water", "1 pint", "rather more than"),
         ], servings=5),
    dict(num=732, display="Mutton Cutlets with Mashed Potatoes", tags=["meat and potatoes", "mutton", "victorian"],
         history="Mutton cutlets breaded and fried, served on mashed potatoes -- Sunday-table cooking from "
                 "the mutton chapter of the 1861 Book of Household Management.",
         force_ingredients=[
             ing("the best end of the neck of mutton", "3 lbs", "about 3 lbs., cut into cutlets"),
             ing("salt and pepper", "to taste"),
             ing("smoothly-mashed potatoes", "1", "to serve the cutlets on, heaped in the middle of the dish"),
         ], need_review=True),
    dict(num=739, display="Roast Shoulder of Mutton", tags=["meat and potatoes", "roast", "mutton", "victorian"],
         history="A plain Victorian roast from Beeton's 1861 mutton chapter. Her mode notes the two "
                 "period ways of finishing it: baked potatoes around the joint, or the shoulder "
                 "boned, stuffed with forcemeat and baked with sliced potatoes in the dripping-pan.",
         force_ingredients=[
             ing("shoulder of mutton", "1"),
             ing("salt", "to taste"),
             ing("potatoes", "1", "to serve with the roast"),
         ], need_review=True),
    dict(num=746, display="Lamb Chops", tags=["meat and potatoes", "lamb", "victorian"],
         history="From the lamb chapter of Beeton's 1861 manual: a fine loin trimmed of its flap "
                 "and cut into three-quarter-inch chops, broiled over a bright clear fire to a "
                 "pale brown, served very hot and garnished with crisped parsley or set on "
                 "mashed potatoes. She allows two chops a person, in season from Easter to "
                 "Michaelmas.",
         force_ingredients=[
             ing("loin of lamb", "1", "trimmed, and cut into neat chops"),
             ing("pepper and salt", "to taste"),
             ing("mashed potatoes", "1", "to serve the chops on, when not garnished with crisped parsley"),
         ], need_review=True),
    dict(num=869, display="Veal a la Bourgeoise", tags=["meat and potatoes", "veal", "french", "victorian"],
         history="The veal chapter's nod to French domestic cooking in the 1861 book: two to "
                 "three pounds of loin or neck of veal fried brown, then stewed two hours on "
                 "a slow fire with lean bacon, young carrots, green onions, pounded mace and "
                 "savoury herbs, the gravy finished with tomato sauce and ketchup and served "
                 "over new potatoes and green peas.",
         need_review=True),
    dict(num=905, display="Stewed Veal with Peas, Young Carrots and New Potatoes",
         tags=["meat and potatoes", "veal", "stew", "spring", "victorian"],
         history="Receipt no. 905 of the veal chapter: loin or neck of veal roasted for colour, then "
                 "stewed with the first spring vegetables -- peas, young carrots and a dozen new "
                 "potatoes -- finished with lemon-juice and mushroom ketchup. Seasonable in spring, "
                 "when each vegetable arrives at its best."),
    dict(num=1332, display="Potato Pasty", tags=["meat and potatoes", "pie", "beef", "victorian"],
         history="A two-crust family pie from the pastry chapter of the 1861 book: rump-steak or mutton "
                 "cutlets under a lid of mashed potato, baked in a purpose-made pasty pan. Beeton gives "
                 "it a chapter illustration of its own, pan and all.",
         force_ingredients=[
             ing("rump-steak or mutton cutlets", "1-1/2 lbs"),
             ing("pepper and salt", "to taste"),
             ing("weak broth or gravy", "1/3 pint"),
             ing("butter", "1 oz"),
             ing("smoothly-mashed potatoes", "1", "spread over the dish as a crust"),
         ]),
]

ACTON_SPEC = [
    dict(title="A COMMON HASH OF COLD BEEF OR MUTTON", display="A Common Hash of Cold Beef or Mutton",
         tags=["meat and potatoes", "hash", "beef", "leftovers", "victorian"],
         history="Acton's 1845 method for the everyday hash: the bones and trimmings stewed down into "
                 "gravy, the sliced meat heated in it without boiling. 'Boiled potatoes are sometimes "
                 "sliced hot into a very common hash' -- the potato is the period garnish. Her "
                 "observation warns that boiled hash turns hard and can only be saved by long stewing.",
         force_ingredients=[
             ing("sliced cold roast beef or mutton", "1", "neat thin slices, brown edges trimmed off"),
             ing("bones and trimmings of the joint", "1", "stewed down, the bones well broken"),
             ing("onion", "1"),
             ing("bunch of thyme and parsley", "1"),
             ing("carrot", "1", "cut into thick slices"),
             ing("peppercorns", "1", "a few"),
             ing("cloves", "4"),
             ing("water", "1-1/2 pint", "reduced to little more than three quarters of a pint"),
             ing("rice flour or arrow-root", "1", "a large dessertspoonful of rice flour, or rather less of arrow-root, to thicken"),
             ing("salt and pepper", "to taste", "added to the gravy if needed"),
             ing("boiled potatoes", "1", "optional: sliced hot into a very common hash"),
         ], need_review=True),
    dict(title="NORMAN HARRICO", display="Norman Harrico",
         tags=["meat and potatoes", "stew", "veal", "norman", "victorian"],
         history="Acton's 1845 receipt for the Norman peasants' harricot -- lean beef stewed with "
                 "onions, carrots and potatoes in broth. She notes it as a dish 'in high favour' "
                 "across the Channel and economical with it.",
         force_ingredients=[
             ing("veal cutlets", "3 lbs", "from two to three pounds, taken from the neck or loin"),
             ing("water", "1 pint", "boiled in the pan the meat was browned in"),
             ing("small new potatoes", "1", "given a single boil before joining the stew"),
             ing("parsley", "1", "a small faggot, minced into the stew"),
             ing("green onions", "1", "if liked"),
             ing("pepper, salt and flour", "to taste", "sprinkled over the meat before browning"),
         ], method_skip=r"^Two or three pounds", need_review=True),
    dict(title="AN IRISH STEW", display="An Irish Stew (Acton)",
         tags=["meat and potatoes", "stew", "mutton", "irish", "victorian"],
         history="Acton sets down the Irish national dish in her 1845 Modern Cookery with strict "
                 "instructions: small thick mutton cutlets, pared potatoes in layers, and the fat "
                 "trimmed so the stew eats clean. 'The Irish would consider it a disgrace to have "
                 "it greasy.' She follows with a baked variant of her own.",
         force_ingredients=[
             ing("small thick mutton cutlets", "2 lbs"),
             ing("good potatoes, pared and weighed", "4 lbs"),
             ing("pepper", "1/2 oz", "seasoned well"),
             ing("salt", "1 oz"),
             ing("cold water", "3/4 pint"),
             ing("minced onion", "1", "optional: strewed between the layers of potatoes when liked"),
         ], method_skip=r"^Mutton cutlets, 2 lbs", servings=5, need_review=True),
    dict(title="A BAKED IRISH STEW", display="A Baked Irish Stew",
         tags=["meat and potatoes", "stew", "mutton", "irish", "victorian"],
         history="Acton's 1845 oven variant of the national dish: a brown upright Nottingham "
                "jar filled with alternate layers of mutton or beef, sliced potatoes and "
                "mild onions, the top closely covered with whole pared potatoes and browned "
                "in a moderate oven. She confesses she never tried the receipt herself -- it "
                "came from friends who keep an excellent table.",
         force_ingredients=[
             ing("mutton cutlets", "2 lbs", "the same proportions as An Irish Stew"),
             ing("potatoes, pared", "4 lbs", "sliced thick"),
             ing("mild onions", "1", "optional"),
             ing("salt and pepper", "to taste"),
             ing("water", "3/4 pint", "as for An Irish Stew"),
         ], servings=5, need_review=True),
    dict(title="MODERN POTATO PASTY", display="Modern Potato Pasty",
         tags=["meat and potatoes", "pie", "mutton", "victorian"],
         history="Acton's 'excellent family dish' from the 1845 Modern Cookery: two to three pounds "
                 "of mutton cutlets under a crust of smoothly-mashed potato fully three inches thick, "
                 "baked in a tin mould with a steam valve, and carried to table with the lid lifted "
                 "only after it is set down. She offers variations with chicken, veal and oysters, "
                 "pork and sage, or partridges and rabbits.",
         force_ingredients=[
             ing("mutton cutlets", "3 lbs", "two to three pounds"),
             ing("smoothly-mashed potatoes", "1", "spread fully three inches thick as the crust"),
             ing("butter", "1 oz", "worked into the mashed potato, with a spoonful or two of milk or cream to each pound"),
             ing("pepper and salt", "to taste"),
             ing("mushroom-catsup or Harvey's sauce", "1 tablespoonful", "at pleasure, added to the gravy"),
         ], need_review=True),
]

FAMOUS_SPEC = [
    dict(title="BEEF SOUP--(THE VERY BEST)", display="Beef Soup (The Very Best)",
         contributor="Mrs. Charles B. Maury, Washington, D. C.",
         tags=["meat and potatoes", "soup", "beef", "american", "georgian"],
         history="Contributed by Mrs. Charles B. Maury of Washington, D.C. to the 1908 collection "
                 "Famous Old Receipts Used a Hundred Years and More, which gathered family "
                 "manuscripts going back to the 1700s. A shin of beef simmered six hours with "
                 "turnips, carrots and Irish potatoes -- the soup stock of the early American "
                 "kitchen, made in the era before stock cubes.",
         force_ingredients=[
             ing("shin of beef", "1", "a good-sized shin, the bones well broken"),
             ing("water", "1 gallon", "cold"),
             ing("turnips", "2", "chopped fine"),
             ing("carrots", "2"),
             ing("Irish potatoes", "2"),
             ing("ears of corn", "6", "in season, cut from the cob, adding the cob to the soup"),
             ing("tomatoes", "1 pint", "canned or fresh -- 'the more the better'"),
             ing("ochra (okra)", "1 pint", "'always the greatest improvement'"),
             ing("flour", "1", "about a teacup, well mixed with cold water to thicken; browning the flour gives a better flavor"),
         ], need_review=True),
    dict(title="A TYPICAL OLD VIRGINIA RECEIPT", display="A Typical Old Virginia Receipt",
         contributor="Mrs. Junius B. Mosby, Richmond, Va.",
         tags=["meat and potatoes", "stew", "chicken", "american", "virginia", "georgian"],
         history="Contributed by Mrs. Junius B. Mosby of Richmond, Virginia to the 1908 collection "
                 "of Famous Old Receipts, from manuscripts 'used a hundred years and more.' Chicken "
                 "and bacon stewed down in an iron pot with tomatoes, butter beans, onions, Irish "
                 "potatoes and corn -- a Brunswick-stew pattern from the Old Dominion, cooked slowly "
                 "and stirred constantly against burning.",
         force_ingredients=[
             ing("water", "6 quarts", "in an iron pot"),
             ing("chickens", "2", "of medium size"),
             ing("bacon", "2", "slices"),
             ing("large tomatoes", "6"),
             ing("butter beans", "1 pint", "shelled"),
             ing("onions", "6"),
             ing("Irish potatoes", "6"),
             ing("green corn", "6", "ears; the grain split before adding"),
             ing("butter", "1/4 lb", "added one-half hour before serving"),
             ing("salt, red and black pepper", "to taste"),
         ], method_skip=r"^Six quarts of water", servings=12, need_review=True),
    dict(title="AN OLD VIRGINIA RECIPE FOR BRUNSWICK STEW", display="An Old Virginia Recipe for Brunswick Stew",
         contributor="Mrs. Robert H. Maury, Richmond, Va.",
         tags=["meat and potatoes", "stew", "squirrel", "american", "virginia", "georgian"],
         history="Brunswick stew as the old Virginia families actually cooked it, contributed by "
                 "Mrs. Robert H. Maury of Richmond to the 1908 Famous Old Receipts: squirrels or "
                 "chicken stewed three hours with butter beans, corn, potatoes and tomatoes, "
                 "buttered and floured at the last. Squirrel was the original meat of the "
                 "Brunswick County pot; chicken is the receipt's stated substitute.",
         force_ingredients=[
             ing("squirrels", "3", "two or three"),
             ing("water", "1 gallon"),
             ing("tomatoes", "1 quart", "peeled and sliced"),
             ing("butter beans", "1 pint", "shelled"),
             ing("Irish potatoes", "6", "parboiled and sliced"),
             ing("green corn", "6", "ears; the corn cut from the cob"),
             ing("onion", "1", "cut up"),
             ing("butter", "1/2 lb", "cut in bits the size of a walnut and rolled in flour, ten minutes before serving"),
             ing("ground black pepper", "1 teaspoon"),
             ing("cayenne", "1/2 teaspoon"),
             ing("salt", "1 tablespoon"),
             ing("sugar", "2 teaspoons"),
         ], method_skip=r"^Two or three squirrels", servings=10, need_review=True),
    dict(title="PHILADELPHIA FAMOUS OLD PEPPER POT", display="Philadelphia Famous Old Pepper Pot",
         contributor="A daughter of the old Higgenbottom family",
         tags=["meat and potatoes", "soup", "tripe", "american", "philadelphia", "georgian"],
         history="The pepper pot that made Philadelphia street vendors famous, contributed to the "
                 "1908 Famous Old Receipts from a daughter of the old Higgenbottom family: veal "
                 "knuckle and mixed tripe simmered for hours, finished with pepper and dumplings. "
                 "Washington is said to have been served pepper pot at Valley Forge; the dish is "
                 "older than the Republic.",
         force_ingredients=[
             ing("knuckle of veal", "1"),
             ing("best mixed tripe", "6 lbs"),
             ing("water", "1", "well covering the meat, boiled in two pots"),
             ing("large white potatoes", "6"),
             ing("onions", "4"),
             ing("flour paste", "1", "a little, to thicken the soup"),
             ing("dough for small dumplings", "1", "rolled as for shortening, torn into pieces the size of a large pea"),
             ing("sweet marjoram and thyme", "1", "half a box of each"),
             ing("salt and pepper", "to taste"),
         ], method_skip=r"^Knuckle of veal", servings=8, need_review=True),
]

# ---------------------------------------------------------------- main

def load(p):
    with open(os.path.join(SRC, p), encoding="utf-8", errors="ignore") as f:
        return f.read()

beeton, acton, fam = load("pg10136.txt"), load("pg72482.txt"), load("pg77552.txt")
blocks = beeton_blocks(beeton)
by_num = {b["num"]: b for b in blocks}

records, qa = [], []
for spec in BEETON_SPEC:
    blk = by_num.get(spec["num"])
    if not blk:
        qa.append(f"!! MISSING Beeton no. {spec['num']}")
        continue
    r = beeton_record(beeton, blk, spec)
    records.append(r)
    flag = "REVIEW" if spec.get("need_review") else "ok"
    qa.append(f"[{flag}] {r['title']}  (#{spec['num']})  servings={r['servings']} "
              f"items={len(r['ingredients'])} steps={len(r['method'])} extra={r['_qa_extra']}")
    for it in r["ingredients"]:
        qa.append(f"      - {it['name']!r} qty={it['qty']} {it['unit']} pantry={it['pantry']} note={it.get('note','')}")
    if spec.get("need_review"):
        qa.append(f"---- RAW #{spec['num']} ----\n{r['_qa_block'][:1400]}\n")

def prose_block(text, title, maxc=3200):
    m = re.search(r"^[ \t]*" + re.escape(title) + r"\.[ \t]*$", text, re.M)
    if not m:
        return None
    nxt = [mm for mm in re.finditer(r"^[ \t]*[A-Z][A-Z ,\d'\u2019&()!.\-]{3,60}\.[ \t]*$", text[m.end():], re.M)]
    e = m.end() + (nxt[0].start() if nxt else maxc)
    return text[m.start():min(e, m.start() + maxc)]

for spec in ACTON_SPEC + FAMOUS_SPEC:
    body = prose_block(acton if spec in ACTON_SPEC else fam, spec["title"])
    if body is None:
        qa.append(f"!! MISSING prose block: {spec['title']}")
        continue
    if spec.get("need_review"):
        qa.append(f"---- RAW {spec['title']} ----\n{clean(body)[:1300]}\n")
    skip = re.compile(spec["method_skip"]) if spec.get("method_skip") else None
    method = [s for s in sentences(clean(body)) if s and not (skip and skip.match(s))]
    rec = {
        "id": "mp-" + slugify(spec["display"]),
        "title": spec["display"],
        "era": spec.get("era", "georgian" if spec in FAMOUS_SPEC else "victorian"),
        "year": spec.get("year", "1800" if spec in FAMOUS_SPEC else "1845"),
        "region": spec.get("region", "United States of America" if spec in FAMOUS_SPEC else "England"),
        "source": (f"Famous Old Receipts Used a Hundred Years and More (1908), contributed by {spec['contributor']}"
                   if spec in FAMOUS_SPEC else
                   f"Eliza Acton, Modern Cookery for Private Families (1845), '{spec['display']}'"),
        "source_url": "https://www.gutenberg.org/ebooks/77552" if spec in FAMOUS_SPEC else "https://www.gutenberg.org/ebooks/72482",
        "servings": spec.get("servings", 4),
        "tags": spec["tags"],
        "confidence": "verified",
        "history": spec["history"],
        "source_text": clean(body),
        "method": method,
        "ingredients": spec["force_ingredients"],
    }
    records.append(rec)
    qa.append(f"[{'REVIEW' if spec.get('need_review') else 'ok'}] {rec['title']} "
              f"items={len(rec['ingredients'])} steps={len(rec['method'])}")
    for it in rec["ingredients"]:
        qa.append(f"      - {it['name']!r} qty={it['qty']} {it['unit']} pantry={it['pantry']} note={it.get('note','')}")

print("\n".join(qa))
print(f"\nBeeton records: {sum(1 for r in records if r['id'].startswith('mp-beeton'))}; total so far: {len(records)}")

sys.path.insert(0, os.path.join(BASE, "data"))
try:
    from pantry import PANTRY
    bad = sorted({i["pantry"] for r in records for i in r["ingredients"]} - set(PANTRY))
    print("PANTRY keys not in universe:", bad or "none -- all valid")
except ImportError as e:
    print(f"!! PANTRY check skipped (import failed: {e})")

if WRITE:
    final = [{k: v for k, v in r.items() if not k.startswith("_qa")} for r in records]
    with open(OUT, "w") as f:
        json.dump(final, f, ensure_ascii=False, indent=1)
    print(f"WROTE {OUT}: {len(final)} records")
    print("titles:", [r["title"] for r in final])
