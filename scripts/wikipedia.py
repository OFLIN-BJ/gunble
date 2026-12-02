#!/usr/bin/env python3
"""
wikipedia.py — GunbleWikipedia (outil du projet Gunble)
=======================================================
Tire du vocabulaire actuel de la Wikipédia en gun (https://guw.wikipedia.org, licence CC BY-SA 4.0).

Sources (à télécharger hors du dépôt, dans ../corpus-externes/guwwiki) :
    https://dumps.wikimedia.org/guwwiki/latest/guwwiki-latest-pages-articles.xml.bz2  -> guwwiki.xml.bz2
    https://dumps.wikimedia.org/guwwiki/latest/guwwiki-latest-langlinks.sql.gz        -> langlinks.sql.gz

Usage :
    python scripts/wikipedia.py

Sorties (data/corpus/wikipedia-gun/) :
    formes.tsv        fréquence et nombre d'articles de chaque forme
    titres.tsv        titres courts dont l'équivalent français ou anglais est connu (liens entre langues)
    a-expliquer.json  mots gun fréquents absents du dictionnaire : « que veut dire … ? », avec exemples
    meta.json
"""

import argparse
import bz2
import gzip
import html
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_ecc_corpus import tokenize  # noqa: E402
from wiktionnaire import flat, key, load_entries  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT.parent / "corpus-externes" / "guwwiki"
OUT = ROOT / "data" / "corpus" / "wikipedia-gun"
WIKT = ROOT / "data" / "corpus" / "wiktionnaire-gun" / "mots.json"


def plain(text: str) -> str:
    """Wikitexte -> texte. Les passages en italique (souvent en anglais) et entre parenthèses sont retirés."""
    t = html.unescape(text)
    t = re.sub(r"<!--.*?-->|<ref[^>]*/>|<ref.*?</ref>|<(gallery|math|nowiki|timeline)\b.*?</\1>", " ", t, flags=re.S)
    for _ in range(6):                                   # modèles et tableaux imbriqués
        t2 = re.sub(r"\{\{[^{}]*\}\}|\{\|[^{}]*?\|\}", " ", t, flags=re.S)
        if t2 == t:
            break
        t = t2
    t = re.sub(r"\[\[(?:[^\[\]|:]+):[^\[\]]*(?:\[\[[^\]]*\]\][^\[\]]*)*\]\]", " ", t)   # fichiers, catégories
    t = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\[https?:[^\]]*\]|https?:\S+", " ", t)
    t = re.sub(r"'''(.*?)'''", r"\1", t)
    t = re.sub(r"''.*?''", " ", t)
    t = re.sub(r"\([^()]*\)", " ", t)
    t = re.sub(r"^[=*#:;|!].*$", " ", t, flags=re.M)
    t = re.sub(r"<[^>]+>|__[A-Z]+__", " ", t)
    return unicodedata.normalize("NFC", t)


def articles():
    x = bz2.decompress((SRC / "guwwiki.xml.bz2").read_bytes()).decode("utf-8")
    for p in re.findall(r"<page>(.*?)</page>", x, re.S):
        if "<ns>0</ns>" in p and "<redirect" not in p:
            m = re.search(r"<text[^>]*>(.*?)</text>", p, re.S)
            yield (int(re.search(r"<id>(\d+)", p).group(1)),
                   html.unescape(re.search(r"<title>(.*?)</title>", p).group(1)), m.group(1) if m else "")


def langlinks():
    s = gzip.open(SRC / "langlinks.sql.gz", "rt", encoding="utf-8", errors="replace").read()
    out = defaultdict(dict)
    for a, b, c in re.findall(r"\((\d+),'([^']*)','((?:[^'\\]|\\.)*)'\)", s):
        if b in ("fr", "en"):
            out[int(a)][b] = c.replace("\\'", "'").replace("_", " ")
    return out


def vocab_etranger(bible_dir: Path):
    """Mots français et anglais (bibles locales) : sert à écarter les citations non traduites."""
    v = set()
    for a in ("LSG", "KJV"):
        p = bible_dir / a / "verses.jsonl"
        if p.exists():
            for line in open(p, encoding="utf-8"):
                v |= set(re.findall(r"[^\W\d_]{3,}", json.loads(line)["text"].lower()))
    return v


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bible-dir", type=Path, default=ROOT.parent / "bible" / "data")
    ap.add_argument("--min-articles", type=int, default=6)
    ap.add_argument("--max", type=int, default=300)
    args = ap.parse_args()

    freq, arts, caps, tot = Counter(), defaultdict(set), Counter(), Counter()
    sents = defaultdict(list)
    arts_list = list(articles())
    for pid, title, text in arts_list:
        for sent in re.split(r"(?<=[.!?])\s+|\n+", plain(text)):
            sent = re.sub(r"\s+", " ", sent).strip()
            toks = [t["form"] for t in tokenize(sent)]
            for w in sent.split()[1:]:
                for t in tokenize(w):
                    tot[t["form"]] += 1
                    caps[t["form"]] += w[:1].isupper()
            for t in toks:
                freq[t] += 1
                arts[t].add(pid)
            if 5 <= len(toks) <= 16 and sent[-1:] in ".!?":
                for t in set(toks):
                    if len(sents[t]) < 12:
                        sents[t].append((len(toks), pid, sent))

    idx, _ = load_entries()
    wikt = {key(f) for g in json.loads(WIKT.read_text(encoding="utf-8")) for f in g["formes"]} if WIKT.exists() else set()
    links = langlinks()

    OUT.mkdir(parents=True, exist_ok=True)
    order = sorted(freq, key=lambda f: (-freq[f], f))
    with open(OUT / "formes.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write("forme\tfrequence\tnb_articles\n")
        for w in order:
            if freq[w] >= 2:
                f.write(f"{w}\t{freq[w]}\t{len(arts[w])}\n")

    same = lambda a, b: bool(a and b) and flat(a.lower())[:4] == flat(b.lower())[:4]
    rows = []
    for pid, title, _t in arts_list:
        l = links.get(pid, {})
        if not l or len(title.split()) > 2 or any(same(title, v) for v in l.values()):
            continue
        rows.append((title, l.get("fr", ""), l.get("en", ""), pid, "connu" if idx.get(key(title)) else "wiktionnaire" if key(title) in wikt else "nouveau"))
    with open(OUT / "titres.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write("titre\tfr\ten\tpage\tetat\n")
        for r in sorted(rows):
            f.write("\t".join(map(str, r)) + "\n")

    etr = vocab_etranger(args.bible_dir)
    titres = {key(r[0]) for r in rows}
    todo, seen = [], set()
    for w in sorted(freq, key=lambda f: (-len(arts[f]), f)):
        k = key(w)
        if (len(arts[w]) < args.min_articles or len(k) < 3 or k in seen or idx.get(k) or k in wikt or k in titres
                or caps[w] > 0.4 * max(1, tot[w]) or (w in etr and w.isascii()) or any(c.isdigit() for c in w) or "'" in w):
            continue
        ex = sorted(sents[w])[:2]
        if not ex:
            continue
        seen.add(k)
        todo.append({"mot": w, "freq": freq[w], "articles": len(arts[w]), "ex": [{"g": s, "page": p} for _n, p, s in ex]})
    (OUT / "a-expliquer.json").write_text(json.dumps(todo[:args.max], ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    (OUT / "meta.json").write_text(json.dumps({
        "source": "https://guw.wikipedia.org", "licence": "CC BY-SA 4.0", "generator": "GunbleWikipedia (scripts/wikipedia.py)",
        "articles": len(arts_list), "mots": sum(freq.values()), "formes": len(freq), "titres_traduits": len(rows),
        "mots_a_expliquer": len(todo)}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] {len(arts_list)} articles, {sum(freq.values())} mots, {len(freq)} formes ; {len(rows)} titres traduits "
          f"({Counter(r[4] for r in rows)}) ; {len(todo)} mots à expliquer")


if __name__ == "__main__":
    main()
