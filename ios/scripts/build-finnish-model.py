#!/usr/bin/env python3
"""Builds Finnish's typing data beside the other languages': HEXKeyboard/TypingModel/fi.hextm
(words and word pairs), fi.validb (other words that are words) and fi.capitals (names).

Google Books has no Finnish, and the free Finnish dictionaries are GPL, so the words come from two
corpora that are open to ship (INPUTS): the Finnish side of ParaCrawl 9's English-Finnish web pages,
which has everyday words, and ParlaMint 5.0's Finnish parliament, which is spelled carefully.
WEB_SHARE of the model's weight is the web's. fi-extra-words.tsv beside this script adds spoken
and chat words neither writes much ("mä", "oon", "niinku"), and spoken_forms the everyday endings
("sanaks", "tullu", "punanen"), as often as dialect interviews (Samples of Spoken Finnish) have
them; noun_forms fills in cases of regular nouns the corpora lack.

No list says what a Finnish word is, so the counts do:
- a web sentence counts once however many pages repeat it, and only when it reads as Finnish
  (FUNCTION_WORDS); one of ADVERTS barely counts, nor does an ABBREVIATION;
- a word ParaCrawl's English side uses far more than its Finnish side is English;
- a spelling with fewer marks than a twin TWIN_RATIO times as common is that word typed without
  its dots ("hyvaa" beside "hyvää"), as for Polish;
- a spelling parliament never writes, a doubled, dropped or swapped letter away from a word
  SLIP_RATIO times as common, is a slip ("kiitoss" beside "kiitos").
The commonest MODEL_WORDS go to the model and the rest, down to MIN_USES uses, to fi.validb: Finnish
inflects so much that a right word the list lacks could be corrected to another. Shares of capitals
are counted after a sentence's first word.

    python3 scripts/build-finnish-model.py <workdir> HEXKeyboard/TypingModel

Downloads 2.7 GB into <workdir>; counts are cached there. Deterministic for the same inputs.
"""
import collections, gzip, hashlib, math, multiprocessing, os, pickle, re, runpy, sys, tarfile
import unicodedata, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = runpy.run_path(str(HERE / "build-typing-model.py"))
CAPITALS = runpy.run_path(str(HERE.parents[1] / "android/benchmark/typing/build-capitals.py"))
PACK = runpy.run_path(str(HERE / "pack-valid-words.py"))
# File in <workdir>: URL, licence, SHA-256 (fetched 2026-12-24).
INPUTS = {
    "en-fi.txt.gz": (
        "https://web-language-models.s3.amazonaws.com/paracrawl/release9/en-fi/en-fi.txt.gz",
        "ParaCrawl release 9, English-Finnish (https://paracrawl.eu), CC0 1.0",
        "f4191c2605f523cd9bafad0935b0fd876abb7c221fe095246287014ab32b3124"),
    "ParlaMint-FI.tgz": (
        "https://www.clarin.si/repository/xmlui/bitstream/handle/11356/2004/ParlaMint-FI.tgz",
        "ParlaMint 5.0, Finnish (http://hdl.handle.net/11356/2004), CC BY 4.0",
        "7475ef89118f128949b17201153250d0aeeeb35fe0e0526cae5e1e617eb8f837"),
    "skn-vrt.zip": (
        "https://www.kielipankki.fi/download/SKN/skn-vrt/skn-vrt.zip",
        "Samples of Spoken Finnish, Institute for the Languages of Finland "
        "(http://urn.fi/urn:nbn:fi:lb-2021112221), CC BY 4.0",
        "e0d592e2acd51b0348442959bf6963d5a2d42cc7e941fef69cb498082d7e8ed2"),
}
PARTS = 4                  # the web's sentences, split by hash so a repeat meets its twin
WEB_SHARE = 0.95
MODEL_WORDS = 250_000      # the most Android's reader takes
MAX_BYTES = 6_200_000
MIN_USES = 3
MIN_PAIR = 6
ENGLISH_RATIO = 3
SLIP_RATIO = 200
TOTAL = 1_000_000_000      # the two corpora's weighted counts, together
LETTERS = "a-zåäöšž"
WORD = re.compile(f"[{LETTERS}]+")
# Words with their inner marks ("EU:n", "linja-auto", "vaa'an"), numbers, and other marks.
TOKEN = re.compile(r"[^\W\d_]+(?:[:'’\-][^\W\d_]+)*|\d+|[^\w\s]")
FUNCTION_WORDS = frozenset(
    "ja on ei se että ole oli niin mutta kun myös joka tai voi ovat hän minä sen sekä kuin jos sinä "
    "tämä mitä ne he olen olet en et eivät mukaan jotka vain nyt jo".split())
# Web sentences with these are mostly pornography or gambling adverts, which would fill the next-word
# slots: their words still count as words, at 1/ADVERTS_COST, but their pairs don't.
ADVERTS = re.compile(r"\b(porno|pillu|kyrpä|seksi|erotii|escort|webcam|kasino|casino|nettikasi|xxx|milf)", re.I)
ADVERTS_COST = 20
# Abbreviations and names of parts ("hdmi", "vpn", "phpbb"): no vowel, or a start no Finnish word or
# common name has. Shops' and forums' pages are full of them and a message hardly is, so they count at
# 1/ABBREVIATION_COST, or a swipe of a word the model lacks reads as one ("hemo" gave "hdmi").
ABBREVIATION = re.compile(
    "(?!(?:bj|bl|br|ch|chl|chr|cl|cr|dj|dr|fj|fl|fr|gh|gl|gn|gr|hr|kh|kl|kn|kr|kv|lj|ph|phr|pl|pr|ps|sc|sch|scr|"
    "sh|shr|sk|skr|sl|sm|sn|sp|spl|spr|sr|st|str|sv|sw|th|thr|tr|ts|tw|wh|št)[aeiouyäöå])"
    "[^aeiouyäöå]{2}.*")
ABBREVIATION_COST = 20
# Pieces of web addresses count as abbreviations, or "cool" swipes as "com".
ADDRESS_PARTS = {"com", "www", "http", "https", "html", "org", "net", "the", "of", "and"}
# fi-extra-words.tsv's tiers, in nats.
TIER_COST = {"0": 7.2, **BUILD["TIER_COST"], "4": 15.0}
# How nearly every speech in parliament opens.
ADDRESS = re.compile(r"\b(kunnioitettu |arvoisa |herra |rouva )+(puhemies|puhenainen)\b[,!.]?", re.I)
# Spoken endings, written -> said: "sanaksi" -> "sanaks", "tulisi" -> "tulis", "tullut" -> "tullu",
# "siistiä" -> "siistii", "nopea" -> "nopee", "taloa" -> "taloo", "kaupassa" -> "kaupas", "mökillä" ->
# "mökil", "ainakin" -> "ainaki", "mennään" -> "mennää". Each gets the share of the written word's
# weight that interviews give it (spoken_shares).
SPOKEN = [(re.compile(ending), spoken) for ending, spoken in (
    ("ksi$", "ks"), ("isi$", "is"), ("([lnrs][uy])t$", r"\1"),
    ("([^aeiouyäö]i)[aä]$", r"\1i"), ("([^aeiouyäö]e)[aä]$", r"\1e"),
    ("([^aeiouyäö])([oö])[aä]$", r"\1\2\2"),
    ("([aeiouyäö])ss[aä]$", r"\1s"), ("([aeiouyäö])ll[aä]$", r"\1l"),
    ("([aeiouyäö]l)t[aä]$", r"\1t"), ("([aeiouyäö]s)t[aä]$", r"\1t"),
    ("kin$", "ki"), ("(aa|ää|ee|ii|oo|öö|uu|yy)n$", r"\1"))]
# Everyday words ("täällä") are commoner said than written: the interviews' written forms add this share of
# the weight, for words said MIN_TALK times.
TALK_SHARE, MIN_TALK = 0.1, 20
# How much commoner "työtä" must be than "työtää" for swipes not to offer the longer one.
LINGER_RATIO = 50
# How everyday spelling writes the interviews' commonest words: "mä" is followed by what follows "minä".
CHAT = {"minä": "mä", "sinä": "sä", "tämä": "tää", "tuo": "toi", "nämä": "nää", "nuo": "noi", "olen": "oon",
        "olet": "oot", "sitten": "sit", "minulla": "mulla", "sinulla": "sulla",
        "minulle": "mulle", "sinulle": "sulle", "mutta": "mut", "kun": "ku", "kyllä": "kyl"}
MIN_TALK_PAIR = 3
# Dating adverts' and web shops' commonest pairs, no next word to offer.
ADVERT_PAIRS = {("olen", "mies"), ("olen", "nainen"), ("nyt", "show"), ("pitää", "sisällään")}
# "punainen" -> "punanen" and its cases, "yhden" -> "yhen": measured the same way.
INEN = re.compile("(.+[aouäö])i(nen|s(?:en|et|t[aä]|i[aä]|een|ess[aä]|est[aä]|ell[aä]|elle|eksi|esti))")
# "onko" -> "onks" and "tuletko" -> "tuletsä" are younger than the interviews: guesses.
ASKS, ASKS_YOU = 0.3, 0.1
STARTS_SENTENCE = set(".!?:\"”»«“–-•|")
# fi.capitals: a share of ALWAYS is capitalised when typed in lowercase, one from SOMETIMES to HELD is
# only listed. A name has at least MIN_CASED uses, RARE_CASED when it is another name's case ("Tomille").
ALWAYS, HELD, SOMETIMES, MIN_CASED, RARE_CASED = 95, 94, 50, 40, 4
# Parliament writes a name this often, at least this share of the time ("Suomen"), whatever the web's
# headings and brands do.
SPEECH_CASED, SPEECH_SHARE = 20, 98
# Names whose lowercase use is as good ("voi jumala", "hyvät herrat", "harakka", a bird and a minister).
ORDINARY = ("jumal", "herr", "harak")
# Countries whose language has the same name, in the cases that mostly mean the language ("puhun suomea").
LANGUAGE = re.compile(
    "(suome|venäjä|viro|ruotsi|norja|tanska|saksa|ranska|espanja|italia|portugali|puola|unkari|turki|kreikka|"
    "kiina|japani|korea|hollanti|islanti|romania|bulgaria|serbia|kroatia|latvia|liettua|ukraina)(a|ä|ksi)")
CASES = re.compile(
    "i?(?:a|ä|n|t|ta|tä|in|en|hin|seen|ssa|ssä|sta|stä|lla|llä|lta|ltä|lle|ksi|na|nä|kin|kaan|kään|ko|kö|"
    "(?:n|ssa|ssä|lla|llä|lle)k(?:in|aan|ään|o|ö))")
# The commonest names, which get the cases the corpora lack.
INFLECTED_NAMES = 6000


def source(name, work):
    path = os.path.join(work, name)
    BUILD["fetch"](INPUTS[name][0], path)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    if h.hexdigest() != INPUTS[name][2]:
        sys.exit(f"{path}: SHA-256 {h.hexdigest()}, expected {INPUTS[name][2]}")
    return path


class Counts:
    def __init__(self):
        self.words, self.pairs = collections.Counter(), collections.Counter()
        self.lower, self.capital = collections.Counter(), collections.Counter()

    def add(self, sentence):
        """Counts `sentence`'s words and pairs when it reads as Finnish. A pair may span a comma,
        which people typing leave out ("luulen, että"), never another mark."""
        tokens = TOKEN.findall(unicodedata.normalize("NFC", sentence))
        lower = [t.lower() for t in tokens if t[0].isalpha()]
        known = FUNCTION_WORDS.intersection(lower)
        if len(lower) < 5 or not known or (len(lower) >= 14 and len(known) < 2):
            return
        if sum(map(len, lower)) < 0.65 * sum(map(len, tokens)):
            return
        previous, start = None, True
        for token in tokens:
            if token == ",":
                continue
            word = token.lower()
            if not WORD.fullmatch(word):
                previous, start = None, token in STARTS_SENTENCE
                continue
            self.words[word] += 1
            if len(token) > 1 and token.isupper():
                previous, start = None, False   # an acronym or a shouted heading
                continue
            if previous:
                self.pairs[previous + " " + word] += 1
            if not start:
                (self.capital if token[0].isupper() else self.lower)[word] += 1
            previous, start = word, False
        if len(self.pairs) > 9_000_000:
            for pair in [p for p, c in self.pairs.items() if c < 2]:
                del self.pairs[pair]


def count_web(args):
    path, part, out = args
    if os.path.exists(out):
        return
    counts, english, adverts, seen = Counts(), collections.Counter(), collections.Counter(), set()
    with gzip.open(path, "rb") as f:
        for line in f:
            columns = line.rstrip(b"\n").split(b"\t")
            finnish = columns[-1]
            if not 20 <= len(finnish) <= 3000:
                continue
            digest = int.from_bytes(hashlib.blake2b(finnish, digest_size=8).digest(), "little")
            if digest % PARTS != part or digest in seen:
                continue
            seen.add(digest)
            text = finnish.decode("utf-8", "replace")
            if ADVERTS.search(text):
                adverts.update(w for w in (t.lower() for t in TOKEN.findall(text)) if WORD.fullmatch(w))
                continue
            counts.add(text)
            english.update(re.findall("[a-z]+", columns[0].decode("utf-8", "replace").lower()))
    save(out, counts, english, adverts)


def count_parliament(path, out):
    if os.path.exists(out):
        return
    counts = Counts()
    with tarfile.open(path) as t:
        for m in t:
            if m.isfile() and re.search(r"\.txt/\d{4}/ParlaMint-FI_[^/]+\.txt$", m.name):
                for line in t.extractfile(m).read().decode("utf-8").splitlines():
                    # Id, tab, speech; the clerk's notes ("[Puhemies koputtaa]") are nobody's words.
                    counts.add(ADDRESS.sub(" . ", re.sub(r"\[[^\]]*\]", " . ", line.split("\t", 1)[-1])))
    save(out, counts)


def save(path, counts, *others):
    pairs = {k: c for k, c in counts.pairs.items() if c > 1}
    with open(path + ".part", "wb") as f:
        pickle.dump((dict(counts.words), pairs, dict(counts.lower), dict(counts.capital), *map(dict, others)), f)
    os.replace(path + ".part", path)


def load(paths):
    total = [collections.Counter() for _ in range(6)]
    for path in paths:
        with open(path, "rb") as f:
            for counter, part in zip(total, pickle.load(f)):
                counter.update(part)
    return total


def slips(word):
    """`word` with one letter dropped from a double, one doubled, or two neighbours swapped."""
    for i, c in enumerate(word):
        if i and word[i - 1] == c:
            yield word[:i] + word[i + 1:]
        else:
            yield word[:i] + c + word[i:]
        if i and word[i - 1] != c:
            yield word[:i - 1] + c + word[i - 1] + word[i + 1:]


def spoken_shares(path):
    """How often each of SPOKEN's changes, INEN's and hd -> h is made in the interviews of Samples of
    Spoken Finnish, whose words come with their written forms, and how often each written form, and each pair
    of them, is said."""
    said, could, plain = collections.Counter(), collections.Counter(), collections.Counter()
    pairs, before = collections.Counter(), None
    with zipfile.ZipFile(path) as z:
        for name in sorted(z.namelist()):
            if not name.endswith(".vrt"):
                continue
            for line in z.read(name).decode("utf-8").splitlines():
                columns = line.split("\t")
                if line.startswith("<") or len(columns) < 3:
                    before = None if line.startswith("<sentence") else before
                    continue
                w, heard = columns[0].lower(), re.sub(f"[^{LETTERS}]", "", columns[2].lower())
                if not WORD.fullmatch(w):
                    before = None
                    continue
                plain[w] += 1
                if before and before != w:
                    pairs[before, w] += 1
                before = w
                if len(w) < 5:
                    continue
                for rule, form in changes(w):
                    could[rule] += 1
                    said[rule] += form == heard
    return {rule: said[rule] / could[rule] for rule in could}, plain, pairs


def changes(w):
    """The spoken forms of `w`, with each one's rule."""
    for rule, (ending, spoken) in enumerate(SPOKEN):
        if m := ending.search(w):
            yield rule, w[:m.start()] + m.expand(spoken)
    if m := INEN.fullmatch(w):
        yield "inen", m[1] + m[2]
    if "hd" in w[1:]:
        yield "hd", w[0] + w[1:].replace("hd", "h")


def spoken_forms(words, names, shares):
    """Everyday spoken spellings of `words` (word -> weight), which carefully written text hardly has,
    as word -> weight."""
    forms = {}
    def add(form, weight):
        if len(form) > 2:
            forms[form] = max(forms.get(form, 0), weight)
    for w, c in words.items():
        if w in names or len(w) < 4:
            continue
        if len(w) >= 5:
            for rule, form in changes(w):
                if rule == "inen" and INEN.fullmatch(w)[1] + "inen" not in words:
                    continue
                add(form, c * shares[rule])
                if rule == "inen":
                    for ending, twice in changes(form):   # "punaiseksi" -> "punaseks"
                        add(twice, c * shares[rule] * shares[ending])
        if w[-2:] in ("ko", "kö") and w[:-2] in words and w != "koko":
            if w[-3] == "t":
                add(w[:-2] + "sä", c * ASKS_YOU)
            else:
                add(w[:-1] + "s", c * ASKS)
    return forms


def lingering(words, spoken, extra):
    """Spoken forms that a finger resting on a swipe's last letter would read as, in place of a far commoner
    word: "työtää" (työtään) for "työtä"."""
    return {w for w in spoken if w[-1] == w[-2] and words[w] <= spoken[w] and w not in extra
            and words.get(w[:-1], 0) >= LINGER_RATIO * words[w]}


def talked(talk, talk_pairs, vocab, talk_scale):
    """The interviews' word pairs as pair -> weight, also in everyday spelling (CHAT): a pair weighs what it
    does after its first word in the interviews, half of it in each spelling of its second word."""
    out = collections.Counter()
    for (a, b), c in talk_pairs.items():
        # "sinä aikana" is "during that", not "you".
        if c >= MIN_TALK_PAIR and not (a == "sinä" and b.endswith("nä" if set("äöy") & set(b) else "na")):
            seconds = [b, CHAT[b]] if b in CHAT else [b]
            for first, scale in [(a, talk_scale), (CHAT.get(a), vocab.get(CHAT.get(a), 0) / talk[a])]:
                for second in seconds:
                    if first in vocab and second in vocab:
                        out[first, second] += c * scale / len(seconds)
    return out


def inflected(word, part):
    """The forms of a loan in fi-extra-words.tsv with their tiers, from its second principal part: a
    verb's infinitive ("droppaa", "dropata") or a noun's genitive ("droppi", "dropin")."""
    back = set("aou") & set(word)
    a, o, u = "aou" if back else "äöy"
    if part.endswith("n"):
        weak = part[:-1]
        forms = ["n", "t", "ss" + a, "st" + a, "ll" + a, "lt" + a, "lle"]
        yield from ((weak + end, "3") for end in forms)
        yield word + a, "3"
        if word[-1] == "i":
            yield word[:-1] + "ej" + a, "3"
            yield word + "en", "3"
            yield word + "in", "4"
            yield word + "i", "4"
        elif word[-1] == "ä":
            yield word[:-1] + "iä", "3"
            yield word[:-1] + "ien", "3"
        return
    # "fiksaa" -> "fiksa", "mergee" -> "merge"
    stem, weak = word[:-1], part[:-2]
    forms = [word + end for end in ("n", "t", "tk" + o, f"m{a}{a}n", f"m{a}{a}", f"m{a}ss{a}", f"m{a}st{a}")]
    forms += [stem + end for end in ("s", "si", "sin", "sit", "is", "isin", "isit", f"nn{u}t", "nn" + u)]
    forms += [weak + end for end in ("t" + a, f"t{a}{a}n", f"t{a}{a}", "ttiin", "ttii", "tt" + u)]
    yield from ((form, "3") for form in forms)


def noun_forms(words, names):
    """Inflections of nouns in o, u, y and ö, whose stem never changes, once the corpora show the
    noun with its genitive and a case ("sipaisu", "sipaisun", "sipaisulla")."""
    for w in list(words):
        if len(w) < 4 or w[-1] not in "ouyö" or w in names or w + "n" not in words:
            continue
        a = "a" if re.search("[aou]", w) else "ä"
        cases = ["ss" + a, "st" + a, "ll" + a, "lt" + a, "lle", "ksi"]
        if any(w + case in words for case in cases):
            yield from (w + e for e in cases + [a, "t", "n" + a, w[-1] + "n", "ni", "si", "mme", "nne", "kin",
                                                "j" + a, "jen", "iss" + a, "ist" + a, "ill" + a, "ilt" + a, "ille", "ihin"])


def percent(some, others):
    return (200 * some + some + others) // (2 * (some + others))


def english_words():
    """Words English writes in lowercase, which headings and product names capitalise in Finnish too, with
    the share of their capitals in English."""
    models = HERE.parent / "HEXKeyboard/TypingModel"
    names = dict(line.split("\t") for line in (models / "en.names").read_text(encoding="utf-8").splitlines())
    words = {*(models / "en.valid").read_text(encoding="utf-8").split(),
             *CAPITALS["model_words"](models / "en.hextm")[0]}
    return {w: int(names.get(w, 0)) for w in words if int(names.get(w, 0)) < 90}


def capitalised(words, extra, low, cap, speech_low, speech_cap):
    """The words of `words` that are names, which the keyboard capitalises when typed in lowercase."""
    english = english_words()

    def share(forms):
        some, all_ = sum(cap[f] for f in forms), sum(cap[f] + low[f] for f in forms)
        return 100 * some / all_ if all_ else 100

    def cases(w):
        # With a weak stem's: "Pekka", "Pekan"
        stems = [w] + [w[:-2] + w[-1]] * (len(w) > 4 and w[-3:-1] in ("kk", "pp", "tt"))
        ends = "t n a ä ssa ssä sta stä lla llä lta ltä lle ksi ja jä jen iä ia ita itä ien iin hin".split()
        if w[-1] not in "aeiouyäö":
            ends += "in ia iä illa illä ilta iltä ille issa issä ista istä".split()
        return {stem + end for stem in stems for end in ends}

    def is_foreign_to_english(w):
        return w not in english or english[w] >= SOMETIMES and share([w]) >= 98 \
            or speech_cap[w] >= 5 and percent(speech_cap[w], speech_low[w]) >= ALWAYS

    def may_be_name(w):
        return not w.startswith(ORDINARY) and not LANGUAGE.fullmatch(w)

    parliament = {w for w in words if speech_cap[w] + speech_low[w] >= SPEECH_CASED
                  and percent(speech_cap[w], speech_low[w]) >= SPEECH_SHARE and share([w]) >= 85}
    names = set()
    for w in words:
        total = cap[w] + low[w]
        if len(w) < 2 or w in extra or not may_be_name(w):
            continue
        if w in parliament:
            names.add(w)
        elif total >= MIN_CASED and share([w]) >= ALWAYS and is_foreign_to_english(w):
            others = cases(w)
            # An ordinary word has lowercase cases; a heading ("tuotetiedot") has none at all.
            if percent(cap[w], low[w]) >= 98 or share(others) >= 90 and sum(cap[f] for f in others) >= 3:
                names.add(w)
    # A rare case form ("Tomille"), and one a few lowercase uses hold back ("Saksasta"), follow their name.
    base = set(names)
    for w in words:
        total = cap[w] + low[w]
        rare = total < MIN_CASED
        if total >= RARE_CASED and share([w]) >= (ALWAYS if rare else 90) and w not in extra and w not in english \
                and may_be_name(w) and any(w[:-k] in base and CASES.fullmatch(w[-k:])
                                           for k in range(1, min(9, len(w) - (2 if rare else 3)))):
            names.add(w)
    return names


def name_forms(words, names, cap):
    """Cases of the commonest names ending in a vowel, whose stem the genitive shows ("Layla", "Laylan",
    but "Matti", "Matin")."""
    stems = [w for w in names if len(w) > 3 and w[-1] in "aeiouyäö" and w[-3:-1] not in ("kk", "pp", "tt")
             and w + "n" in names and 20 * cap[w + "n"] >= cap[w]]
    for w in sorted(stems, key=lambda w: (-cap[w], w))[:INFLECTED_NAMES]:
        a = "a" if re.search("[aou]", w) else "ä"
        yield from (w + end for end in ("lle", "ll" + a, "lt" + a, "ss" + a, "st" + a, "kin", "nkin") if w + end not in words)


def main(work, folder):
    os.makedirs(work, exist_ok=True)
    web_path, speech_path = source("en-fi.txt.gz", work), source("ParlaMint-FI.tgz", work)
    web_files = [os.path.join(work, f"web-{i}.pickle") for i in range(PARTS)]
    speech_file = os.path.join(work, "parliament.pickle")
    with multiprocessing.Pool(PARTS) as pool:
        pool.map(count_web, [(web_path, i, out) for i, out in enumerate(web_files)], chunksize=1)
    count_parliament(speech_path, speech_file)
    web, web_pairs, low, cap, english, adverts = load(web_files)
    speech, speech_pairs, speech_low, speech_cap, _, _ = load([speech_file])
    for w, c in adverts.items():
        web[w] += c / ADVERTS_COST
    web_total, speech_total, english_total = sum(web.values()), sum(speech.values()), sum(english.values())
    scale = {"web": TOTAL * WEB_SHARE / web_total, "speech": TOTAL * (1 - WEB_SHARE) / speech_total}

    def weighted(a, b):
        return {k: a.get(k, 0) * scale["web"] + b.get(k, 0) * scale["speech"] for k in sorted(set(a) | set(b))}

    extra, as_counted = {}, set()
    for line in (HERE / "fi-extra-words.tsv").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            word, tier, *part = line.split("\t")
            assert WORD.fullmatch(word), word
            if tier == "=":
                as_counted.add(word)
                continue
            for form, cost in [(word, tier), *(inflected(word, part[0]) if part else [])]:
                extra[form] = max(extra.get(form, 0), TOTAL * math.exp(-TIER_COST[cost]))
    uses = {w: web[w] + speech[w] for w in sorted(set(web) | set(speech))}
    words = counted = weighted(web, speech)
    words = {w: c for w, c in words.items() if uses[w] >= MIN_USES and (len(w) > 1 or w in extra)
             and (speech[w] >= 5 or english[w] / english_total <= ENGLISH_RATIO * web[w] / web_total)}
    kept = BUILD["without_plain_twins"](words, speech)
    slipped = {w for w, c in kept.items() if speech[w] < 2 and any(kept.get(s, 0) >= SLIP_RATIO * c for s in slips(w))}
    words = {w: c for w, c in kept.items() if w not in slipped}
    words.update((w, counted[w]) for w in sorted(as_counted) if w in counted)
    abbreviations = {w for w in words if (w in ADDRESS_PARTS or ABBREVIATION.fullmatch(w))
                     and w not in as_counted}
    for w in abbreviations:
        words[w] /= ABBREVIATION_COST
    low.update(speech_low)
    cap.update(speech_cap)
    names = {w for w in words if cap[w] > low[w]}
    shares, talk, talk_pairs = spoken_shares(source("skn-vrt.zip", work))
    talk_scale = TOTAL * TALK_SHARE / sum(talk.values())
    for w, c in talk.items():
        if w in words and c >= MIN_TALK:
            words[w] += c * talk_scale
    print("spoken shares:", ", ".join(f"{SPOKEN[k][0].pattern if isinstance(k, int) else k} {v:.2f}"
                                      for k, v in shares.items()))
    for w in noun_forms(words, names):
        words.setdefault(w, scale["web"])
    # Loudest last: a hand-written word's tier, a spoken form's share, or its own count.
    spoken = spoken_forms(words, names, shares)
    for w, c in [*spoken.items(), *extra.items()]:
        words[w] = max(words.get(w, 0), c)
    is_name = capitalised(words, extra, low, cap, speech_low, speech_cap)
    for w in name_forms(words, is_name, cap):
        words.setdefault(w, scale["web"])
        is_name.add(w)
    tapped_only = lingering(words, spoken, extra)
    ranked = sorted(words, key=lambda w: (w in tapped_only, -words[w], w))
    vocab = {w: words[w] for w in ranked[:MODEL_WORDS]}
    print(f"{web_total:,.0f} web and {speech_total:,} parliament words; {len(words):,} spellings kept, "
          f"{len(slipped):,} slips left out")
    pairs = {}
    for k in sorted(set(web_pairs) | set(speech_pairs)):
        a, b = k.split(" ")
        if a not in vocab or b not in vocab or a == "sun" or (a, b) in ADVERT_PAIRS:
            continue
        if web_pairs.get(k, 0) + speech_pairs.get(k, 0) >= MIN_PAIR:
            c = web_pairs.get(k, 0) * scale["web"] + speech_pairs.get(k, 0) * scale["speech"]
            pairs[k.encode("utf-8")] = c / ABBREVIATION_COST if abbreviations & {a, b} else c
            if a == "sinun":   # the web's "sun" is Sun Microsystems
                pairs[f"sun {b}".encode("utf-8")] = c * vocab["sun"] / vocab["sinun"]
    for (a, b), c in talked(talk, talk_pairs, vocab, talk_scale).items():
        k = f"{a} {b}".encode("utf-8")
        pairs[k] = max(pairs.get(k, 0), c) if a in extra else pairs.get(k, 0) + c
    BUILD["write_model"]("fi", vocab, TOTAL, pairs, os.path.join(folder, "fi.hextm"), 0, MAX_BYTES)

    valid = sorted(w.encode("utf-8") for w in ranked[MODEL_WORDS:])
    data = PACK["pack"](valid)
    Path(folder, "fi.validb").write_bytes(data)
    print(f"fi.validb: {len(valid):,} words, {len(data):,} bytes")

    rows = []
    for w in is_name:
        rows.append((w.encode("utf-8"), max(ALWAYS, percent(cap[w], low[w])) if cap[w] else 100))
    for w in vocab:
        if w not in is_name and w not in extra and len(w) > 1 and cap[w] + low[w] >= MIN_CASED \
                and percent(cap[w], low[w]) >= SOMETIMES:
            rows.append((w.encode("utf-8"), min(HELD, percent(cap[w], low[w]))))
    Path(folder, "fi.capitals").write_bytes(b"".join(b"%s\t%d\n" % row for row in sorted(rows)))
    print(f"fi.capitals: {len(rows):,} words")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
