"""Finnish held-out typing set in held-out/'s format, made as synthetic_sets.py makes Bokmål's:
Tatoeba sentences (CC BY 2.0 FR, or CC0 where released so) on Finnish's eleven-key rows
(qwertyuiopå / asdfghjklöä / zxcvbnm, 36 pt pitch), each tap sampled from the measured per-key
offset and per-row spread, 2% of spaces missed, a space tap landing on a letter typed as it.

The English benchmark's input.json, where those offsets are, isn't in the repository, so they are
read back from Bokmål's and Polish's committed sets, which were sampled from them: each letter's
mean offset, each row's mean spread. å, ö and ä, which QWERTY lacks, take their row's average.

Writes OUTDIR/fi.tsv.gz (2,000 test rows: Tatoeba ID, contributor, reference with the source's
case, the literal hit keys with Shift where the reference has a capital, taps) and OUTDIR/fi-dev.tsv.gz
(1,000 other sentences, the same format, to tune on).
fin_sentences_detailed.tsv.bz2 is https://downloads.tatoeba.org/exports/per_language/fin/ (2026-12-24).
Usage: python3 finnish_set.py fin_sentences_detailed.tsv.bz2 OUTDIR"""
import bz2, collections, gzip, os, random, re, statistics, sys, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROWS = ["qwertyuiopå", "asdfghjklöä", "zxcvbnm"]
ALPHABET = "abcdefghijklmnopqrstuvwxyzåäö"
PITCH, ROW_Y, TOP = 36.0, [66.5, 122.5, 178.5], 44.5
SPACE = (64.76, 212.0, 238.34, 45.0)
SPACE_OMIT = 0.02
SEEDS = (29, 20261224)
MEASURED = {"nb": (["qwertyuiopå", "asdfghjkløæ", "zxcvbnm"], 36.0), "pl": (["qwertyuiop", "asdfghjkl", "zxcvbnm"], 39.5)}


def geometry(rows, pitch):
    return {c: (21 + pitch * i if len(letters) == 11 else 201 + (i - (len(letters) - 1) / 2) * pitch, ROW_Y[r], r)
            for r, letters in enumerate(rows) for i, c in enumerate(letters)}


def measured():
    """(letter -> mean offset, row -> spread, the space bar's mean and spread) of the committed sets."""
    offsets, space = collections.defaultdict(list), []
    for lang, (rows, pitch) in MEASURED.items():
        keys = geometry(rows, pitch)
        with gzip.open(os.path.join(HERE, "held-out", lang + ".tsv.gz"), "rt", encoding="utf-8") as f:
            for line in f:
                _, _, text, _, points = line.rstrip("\n").split("\t")
                taps = [tuple(map(float, p.split(","))) for p in points.split()]
                if len(taps) != len(text) + 1:   # a missed space: which one isn't recorded
                    continue
                for c, (x, y) in zip(text.lower() + " ", taps):
                    if c == " ":
                        space.append((x, y))
                    elif c in keys and c in "".join(ROWS):
                        offsets[c].append((x - keys[c][0], y - keys[c][1]))
    mean = {c: tuple(map(statistics.fmean, zip(*v))) for c, v in offsets.items()}
    spread, average = {}, {}
    for r, letters in enumerate(ROWS):
        known = [c for c in letters if c in mean and c != "å"]
        spread[r] = tuple(statistics.fmean(statistics.stdev(axis) for axis in axes)
                          for axes in zip(*(tuple(zip(*offsets[c])) for c in known if len(offsets[c]) > 99)))
        average[r] = tuple(map(statistics.fmean, zip(*(mean[c] for c in known))))
        mean.update({c: average[r] for c in letters if c not in known})
    return mean, spread, tuple(map(statistics.fmean, zip(*space))), tuple(map(statistics.stdev, zip(*space)))


KEYS = geometry(ROWS, PITCH)
OFFSET, ROW_SD, SPACE_MU, SPACE_SD = measured()


def hit(x, y):
    if y >= ROW_Y[2] + 28:
        return " " if SPACE[0] <= x < SPACE[0] + SPACE[2] else None
    row = 0 if y < ROW_Y[0] + 28 else 1 if y < ROW_Y[1] + 28 else 2
    xs = [KEYS[c][0] for c in ROWS[row]]
    if row == 2 and (x < xs[0] - PITCH / 2 or x >= xs[-1] + PITCH / 2):
        return None
    return min(ROWS[row], key=lambda c: abs(KEYS[c][0] - x))


def letter(rng, c):
    cx, cy, row = KEYS[c]
    for _ in range(20):
        x = rng.gauss(cx + OFFSET[c][0], ROW_SD[row][0])
        y = max(rng.gauss(cy + OFFSET[c][1], ROW_SD[row][1]), TOP)
        if hit(x, y) is not None:
            return x, y, hit(x, y)
    return cx, cy, c


def space(rng, last):
    for _ in range(20):
        x, y = rng.gauss(SPACE_MU[0], SPACE_SD[0]), rng.gauss(SPACE_MU[1], SPACE_SD[1])
        k = hit(x, y)
        if k == " " or (not last and k is not None):
            return x, y, k
    return SPACE[0] + SPACE[2] / 2, SPACE[1] + SPACE[3] / 2, " "


def sentences(source):
    word, rows, seen = re.compile(f"[{ALPHABET}]+"), [], set()
    with bz2.open(source, "rt", encoding="utf-8") as f:
        for line in f:
            sid, _, text, owner = line.rstrip("\n").split("\t")[:4]
            text = unicodedata.normalize("NFC", text)
            if "'" in text or "\u2019" in text:
                continue
            words = re.sub(r"[.,!?;:\"()\u201e\u201c\u201d\u201a\u2018\u00bb\u00ab\u2013\u2014\-]", " ", text).split()
            key = " ".join(words).lower()
            if 3 <= len(words) <= 14 and key not in seen and all(word.fullmatch(w.lower()) for w in words):
                seen.add(key)
                rows.append((sid, owner, words))
    random.Random(SEEDS[0]).shuffle(rows)
    return rows


def main(source, folder):
    rng, rows = random.Random(SEEDS[1]), sentences(source)
    for name, part in (("fi", rows[:2000]), ("fi-dev", rows[2000:3000])):
        out = []
        for sid, owner, words in part:
            taps, shown = [], []
            for i, w in enumerate(words):
                for c in w:
                    x, y, k = letter(rng, c.lower())
                    taps.append((x, y)); shown.append(k.upper() if c.isupper() else k)
                last = i == len(words) - 1
                if last or rng.random() >= SPACE_OMIT:
                    x, y, k = space(rng, last)
                    taps.append((x, y)); shown.append(k)
            out.append("\t".join([sid, owner or "\\N", " ".join(words), "".join(shown),
                                  " ".join(f"{round(x, 2)},{round(y, 2)}" for x, y in taps)]))
        with open(os.path.join(folder, name + ".tsv.gz"), "wb") as raw, gzip.GzipFile("", "wb", fileobj=raw, mtime=0) as g:
            g.write(("\n".join(out) + "\n").encode("utf-8"))
    print(f"{len(rows):,} sentences fit; {len(set(o for _, o, _ in rows[:2000]))} contributors in the test set")


if __name__ == "__main__":
    main(*sys.argv[1:])
