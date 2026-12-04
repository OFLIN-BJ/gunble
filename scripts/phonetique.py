"""Prononciation déduite de l'écriture, pour les langues du Bénin et du Togo écrites selon l'alphabet national
(bariba, ditammari, mina…). L'écriture de ces langues est presque phonétique : on transcrit lettre par lettre en API
et on découpe en syllabes, comme les prononciations du gun (/ā.bò/).

Ce n'est qu'une proposition : les Bibles ne notent pas toujours les tons, et une lettre peut se dire autrement selon
le parler. Chaque fiche le signale ; un locuteur corrige le champ `phonetic`.

    from phonetique import phonetique
    phonetique("gbɛ̃ɛ")      -> "/g͡bɛ̃ː/"
    phonetique("wètriviwo")  -> "/wè.tri.vi.wo/"
"""
import unicodedata

VOYELLES = set("aeiouɛɔəɪʊ")
# lettres de l'alphabet national -> API (les digraphes d'abord)
DIGRAPHES = {"gb": "g͡b", "kp": "k͡p", "ŋm": "ŋ͡m", "ny": "ɲ", "ts": "t͡s", "dz": "d͡z"}
LETTRES = {"c": "t͡ʃ", "j": "d͡ʒ", "y": "j", "ƒ": "ɸ", "ʋ": "β", "đ": "ɖ", "ɑ": "a", "ɡ": "g", "r": "r"}
NASALES = {"n", "m"}
TILDE = "̃"


def _unites(mot: str) -> list:
    """[(api, voyelle?, marques)] : une voyelle garde ses tons et son tilde."""
    s = unicodedata.normalize("NFD", mot.lower().replace("’", "'"))
    s = "".join(LETTRES.get(c, c) if c in "ɑɡđ" else c for c in s)
    u, i = [], 0
    while i < len(s):
        c = s[i]
        if unicodedata.category(c) == "Mn":          # marque sans lettre devant : on l'ignore
            i += 1
            continue
        if c in VOYELLES:
            j = i + 1
            while j < len(s) and unicodedata.category(s[j]) == "Mn":
                j += 1
            u.append((c, True, s[i + 1:j]))
            i = j
            continue
        if c == "'" and u:                          # wɔ'ɔ : coup de glotte entre deux voyelles
            u.append(("ʔ", False, ""))
            i += 1
            continue
        if not c.isalpha():
            i += 1
            continue
        d = s[i:i + 2]
        if d in DIGRAPHES and not (i + 2 < len(s) and s[i + 1] == "y" and s[i + 2] in VOYELLES and d != "ny"):
            u.append((DIGRAPHES[d], False, ""))
            i += 2
            continue
        u.append((LETTRES.get(c, c), False, ""))
        i += 1
    return u


def phonetique(mot: str) -> str:
    """Prononciation proposée entre barres obliques, syllabes séparées par des points ; "" si rien à transcrire."""
    u = _unites(mot)
    if not any(v for _, v, _ in u):
        return ""
    syllabes, cur = [], ""
    a_voyelle = False
    precedente = None                                # (lettre, marques) de la dernière voyelle
    for k, (l, v, m) in enumerate(u):
        suivant = u[k + 1] if k + 1 < len(u) else None
        if v:
            tons = m.replace(TILDE, "")
            if precedente and precedente[0] == l and (not tons or tons == precedente[1].replace(TILDE, "")) and cur.endswith(precedente[0] + precedente[1]):
                cur += "ː"                           # voyelle doublée : longue (gbɛ̃ɛ -> g͡bɛ̃ː)
                precedente = None
                continue
            if a_voyelle:                            # deux voyelles différentes : deux syllabes
                syllabes.append(cur)
                cur = ""
            cur += l + m
            a_voyelle, precedente = True, (l, m)
            continue
        precedente = None
        # consonne : fin de syllabe (n, m nasales avant une consonne ou en fin de mot, ou dernière consonne du mot),
        # sinon début de la suivante
        avant_voyelle = any(x[1] for x in u[k + 1:k + 3]) and not (suivant and not suivant[1] and not any(x[1] for x in u[k + 1:k + 2]) and l in NASALES)
        coda = a_voyelle and (suivant is None or (l in NASALES and not suivant[1]) or not any(x[1] for x in u[k + 1:]))
        if coda:
            cur += l
            continue
        if a_voyelle and avant_voyelle:
            syllabes.append(cur)
            cur, a_voyelle = "", False
        cur += l
    syllabes.append(cur)
    return "/" + ".".join(s for s in syllabes if s) + "/"


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for m in sys.argv[1:] or ["gbɛ̃ɛ", "baaba", "wètriviwo", "àbɔglìgo", "sekɛ̀l", "nyikɔ", "àkpàfiɔ̃", "baatɔnum", "tɔnu",
                              "kponɔ̀", "èsì", "àtisògaa", "jɛ̃gbɔ̃zã", "àŋùtidàtɔwo", "xixea", "ŋɔ̀ti"]:
        print(f"{m:14} {phonetique(m)}")
