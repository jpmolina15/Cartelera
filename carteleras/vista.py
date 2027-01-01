"""Arma la pantalla nueva de jpelis (templates/jpelis.html) con el dataset de run.py.

    python3 -m carteleras.vista salida/datos.json destino.html

No sale a la red ni inventa nada: los horarios se copian tal cual y lo que falta no se muestra. Lo escrito a mano
(críticas, género, afiche propio) vive en data/notas.json, por clave de película; sin notas, la ficha se arma sola.
"""
import json
import pathlib
import re
import sys
import zlib

from .scores import norm
from .unify import horaComparable

RAIZ = pathlib.Path(__file__).resolve().parent.parent
PLANTILLA = RAIZ / "templates" / "jpelis.html"
APP = RAIZ / "templates" / "app.js"
NOTAS = RAIZ / "data" / "notas.json"
SIGLAS = {"II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "CIA", "UBA", "BTS", "DJ", "TV", "ET", "3D"}
CINE_DE = {"Argentina": "argentino", "Francia": "francés", "España": "español", "Alemania": "alemán", "Italia": "italiano",
           "Brasil": "brasileño", "Uruguay": "uruguayo", "Chile": "chileno", "Reino Unido": "británico", "Japón": "japonés",
           "Corea del Sur": "coreano", "México": "mexicano"}
# Temas que se reconocen en el título, el género o la sinopsis: (nombre, patrón, motivo para relacionar dos películas).
# El orden importa: el primero que aparece elige el dibujo del afiche.
TEMAS = (
    ("terror", r"\bterror\b|\bdemonio|\bvampir|\bzombi|\bfantasma", "También es para asustarse"),
    ("magia", r"\bmagi|\bhechizo|\bbruja", "También tiene magia"),
    ("espacio", r"ciencia ficci|\bgalaxia|\bplaneta|\buniverso", "Otro viaje a mundos imposibles"),
    ("futbol", r"\bf[uú]tbol|\bmundial(?:es)? (?:de )?m[eé]xico|\bgol(?:es)?\b", "También hay fútbol"),
    ("mar", r"\bbarco|\bsubmarin|\bmar\b(?! del plata)|\bisla\b|\boc[eé]ano", "También transcurre junto al mar"),
    ("navidad", r"\bnavidad", "También pasa en Navidad"),
    ("guerra", r"\bguerra\b|\bsoldado|\bcampo de batalla|\bmalvinas", "También la atraviesa una guerra"),
    ("escribir", r"\bescritor|\bescribe\b|\bnovela\b|\bperiodista", "Otra historia de alguien que escribe"),
    ("dictadura", r"\bdictadura|\bgolpe de estado|\bfranco\b(?!-)", "También la cruza una dictadura"),
    ("fe", r"\bpapa francisco|\biglesia|\bsacerdote|\bmonja", "También habla de la fe"),
    ("cine", r"\bdirector(?:a)? de cine|\bactriz\b|\bser actor\b|\brodaje|\bruedan\b", "Otra historia de gente de cine"),
    ("amor", r"\bamor\b|\bamantes?\b|\benamora|\baventura amorosa|\bcasarse", "Otra historia de amor"),
    ("crimen", r"\bcrimen|\basesin|\bmata a\b|\bpolicial|\bdelincuente|\bprisi[oó]n", "También hay un crimen de por medio"),
    ("casa", r"\bcasa abandonada|\bmansi[oó]n|\bhereda", "También empieza con una herencia"),
    ("adolescencia", r"\badolescen|\btiene 1[2-9] años|\bde 1[2-9] años|\bcumplir trece", "También es una historia de crecer"),
    ("hospital", r"\bhospital", "También pasa en un hospital"),
    ("familia", r"\bfamilia|\bhermanos?\b|\bpadres\b", "Otra historia de familia"),
    ("trabajo", r"\bdespedido|\bmultinacional|\bbancarrota|\bmercado laboral", "También empieza por un problema de trabajo"),
    ("ciudad", r"\bbuenos aires|\bpar[ií]s|\bmadrid|\bberl[ií]n|\bsuburbio", None),
)
MOTIVO = {n: m for n, _, m in TEMAS if m}
COMUNES = set("""el la los las un una unos unas de del al a en y e o u que se su sus con sin por para como mas pero no ni lo le les
 es son fue ser esta este esto ha han desde hasta entre sobre tras cuando donde quien cuyo muy ya tan dos tres anos ano vida
 historia pelicula film nueva nuevo gran todo toda todos todas otra otro mientras durante contra hacia cada mismo debe solo
 the of and to""".split())


NO_PROPIOS = {"mar", "arco", "parte", "guerra", "papa", "rey", "reina", "doctor"}


def temas(f):
    texto = " ".join(f.get(c) or "" for c in ("titulo", "genero", "sinopsis")).lower()
    return [n for n, patron, _ in TEMAS if re.search(patron, texto)]


def titulo_legible(f):
    """'DUNA: PARTE TRES' -> 'Duna: Parte tres'. Los nombres propios se reconocen porque la sinopsis, el título
    original o el elenco los escriben con mayúscula en medio de una frase."""
    t = re.sub(r":(?=\S)", ": ", (f.get("titulo") or "").strip())
    if t != t.upper():
        return t
    for otro in (f.get("titulo_local"), f.get("original"), f.get("titulo_original")):
        if otro and otro != otro.upper() and norm(otro) == norm(t):
            return otro
    propios = {}
    for texto in (f.get("sinopsis"), f.get("original"), f.get("elenco"), f.get("director")):
        for m in re.finditer(r"(?<=[\wáéíóúñü,;] )([A-ZÁÉÍÓÚÑ][\wáéíóúñü]+)", texto or ""):
            if m.group(1) != m.group(1).upper():
                propios[norm(m.group(1))] = m.group(1)
    salida, inicio = [], True
    for p in t.split():
        limpia = norm(p)
        if limpia in SIGLAS:
            q = p
        elif limpia in propios and limpia.lower() not in COMUNES | NO_PROPIOS:
            q = re.sub(r"[^\W\d_]+", propios[limpia], p, count=1)
        else:
            q = p.lower()
        if inicio:
            q = re.sub(r"[^\W\d_]", lambda m: m.group().upper(), q, count=1)
        salida.append(q)
        inicio = p.endswith((":", ".", "?", "!"))
    return " ".join(salida)


def minutos(t):
    m = re.fullmatch(r"\s*(?:(\d+)\s*h)?\s*(?:(\d+)\s*m(?:in)?)?\s*", t or "")
    if not m or not (m[1] or m[2]):
        return None
    return int(m[1] or 0) * 60 + int(m[2] or 0)


def resumen(t, tope=300):
    """Las primeras oraciones completas que entran en `tope` caracteres."""
    t = re.sub(r"\s+", " ", t or "").strip()
    if len(t) <= tope:
        return t
    corte = max(t.rfind(s, 80, tope) for s in (". ", "? ", "! "))
    if corte > 0:
        return t[:corte + 1]
    return t[:t.rfind(" ", 0, tope)].rstrip(",;: ") + "…"


def genero(f):
    g = f.get("genero") or ", ".join(f.get("generos_tmdb") or [])
    if g:
        partes = [p.strip() for p in g.split(",") if p.strip()][:2]
        partes[0] = partes[0].capitalize()
        return partes[0] + (" y " + partes[1].lower() if len(partes) > 1 else "")
    if f.get("tipo") == "ciclo":
        return "Ciclo"
    s = (f.get("sinopsis") or "").lower()
    return "Documental" if re.match(r".{0,60}\bdocumental\b", s) else ""


def puntajes(f):
    """[valor, qué es, enlace]. Solo fuentes que se pueden leer; Letterboxd va como enlace, sin número."""
    p = []
    if f.get("rt") is not None:
        p.append([f"{f['rt']}%", "de la crítica", f.get("rt_url")])
    if f.get("rt_pub") is not None:
        p.append([f"{f['rt_pub']}%", "del público, en Rotten Tomatoes" if p else "del público en Rotten Tomatoes", f.get("rt_url")])
    if f.get("score"):
        p.append([str(f["score"]).replace(".", ","), "de 10 en TMDB", f"https://www.themoviedb.org/movie/{f['tmdb_id']}"])
    return p


def _nota(f):
    vals = [f[c] for c in ("rt", "rt_pub") if f.get(c) is not None] + ([f["score"] * 10] if f.get("score") else [])
    return sum(vals) / len(vals) if vals else 0


def parecidas(films, notas, cuantas=3):
    """Para cada película, las más cercanas por género, tema de la sinopsis, director y origen, con el motivo."""
    claves = [k for k, f in films.items() if f.get("tipo") != "ciclo"]
    tem = {k: temas(films[k]) for k in claves}
    gen = {k: {norm(g) for g in re.split(r",| y ", (notas.get(k) or {}).get("genero") or genero(films[k])) if g.strip()} for k in claves}
    pais = {k: (films[k].get("origen") or "").split("/")[0].strip() for k in claves}
    salida = {}
    for k in claves:
        mano = [[o, m] for o, m in (notas.get(k) or {}).get("parecidas", []) if o in films]
        candidatas = []
        for o in claves:
            if o == k or o in [x[0] for x in mano]:
                continue
            motivos = []
            if films[k].get("director") and norm(films[k]["director"]) == norm(films[o].get("director")):
                motivos.append((3, "También la dirige " + films[k]["director"]))
            comun = gen[k] & gen[o]
            if comun:
                g = next(x for x in re.split(r",| y ", (notas.get(o) or {}).get("genero") or genero(films[o])) if norm(x) in comun).strip().lower()
                motivos.append((1.2 * len(comun), f"También es {'un ' if g in ('drama', 'documental', 'policial') else 'de '}{g}"))
            for t in tem[k]:
                if t in tem[o] and t in MOTIVO:
                    motivos.append((1.1, MOTIVO[t]))
            if pais[k] in CINE_DE and pais[k] == pais[o]:
                motivos.append((.8, "También es cine " + CINE_DE[pais[k]]))
            if not motivos:
                continue
            total = sum(m[0] for m in motivos) + _nota(films[o]) / 400
            texto = next((m[1] for m in sorted(motivos, key=lambda m: -m[0]) if m[1]), None)
            if texto:
                candidatas.append((total, o, texto))
        candidatas.sort(key=lambda c: (-round(c[0], 1), zlib.crc32((k + c[1]).encode())))   # los empates no repiten siempre las mismas
        salida[k] = (mano + [[o, m] for _, o, m in candidatas])[:cuantas]
    return salida


def _horarios(cines, dias):
    """{sala: ['13:20 22:10', '', ...]} en el orden de los días; la trasnoche va al final."""
    h = {}
    for sala, por_dia in cines.items():
        h[sala] = [" ".join(sorted({r["h"] for r in por_dia.get(d, [])}, key=horaComparable)) for d in dias]
    return h


def armar(dataset, notas=None):
    notas = notas or {}
    films, dias = dataset["films"], dataset["days"]
    salas = {i: [s["corto"], s["barrio"], s["lat"], s["lon"], s["url"], int(s["alcance"] == "dia"), int(s["cobertura"] == "parcial"),
                 int(s["con_datos"])] for i, s in dataset["salas"].items()}
    cerca = parecidas(films, notas)
    F = {}
    for k, f in films.items():
        n = notas.get(k) or {}
        F[k] = dict(
            t=n.get("titulo") or titulo_legible(f), g=n.get("genero") or genero(f), d=f.get("director") or n.get("director") or "",
            m=minutos(f.get("duracion")), o=(f.get("origen") or "").replace("/", " y "), s=n.get("sinopsis") or resumen(f.get("sinopsis")),
            n=puntajes(f), h=_horarios(f["cines"], dias), q=cerca.get(k, []), a=n.get("afiche"), e=(temas(f) or [None])[0],
            lb=("https://letterboxd.com/film/" + n["letterboxd"] + "/") if n.get("letterboxd")
            else (f"https://letterboxd.com/tmdb/{f['tmdb_id']}/" if f.get("tmdb_id") else None),
            im=n.get("imdb") or f.get("imdb_id"),
            c=[[c["medio"], c["url"], c["nota"]] for c in n.get("criticas", [])],
            p=[[p["nombre"], p["url"]] for p in (f.get("plataformas") or n.get("plataformas") or [])],
            u=f.get("url") if f.get("tipo") == "ciclo" else None,
            # Lo que necesita el cruce con la watchlist de Letterboxd (mismo código que la pantalla anterior).
            w=[f["tmdb_id"], f.get("anio_tmdb"), f.get("titulo_en"), f.get("titulo_original"), f.get("titulo_local")] if f.get("tmdb_id") else None)
        F[k] = {c: v for c, v in F[k].items() if v not in (None, "", [])}
        F[k].setdefault("h", {})
    orden = sorted(F, key=lambda k: (-len(F[k]["h"]), -sum(len(x.split()) for h in F[k]["h"].values() for x in h), k))
    F = {k: F[k] for k in orden}
    cat = dataset.get("catalogo") or []
    _sumar_catalogo(F, films, cat, bool(dataset.get("afiches_tmdb")))
    return {"S": salas, "F": F, "D": dias, "R": dataset["relevado"],
            "T": any(f.get("tmdb_id") for f in films.values()) or bool(cat)}


def _sumar_catalogo(F, films, cat, afiches):
    """Catálogo «En casa» (carteleras/catalogo.py). `ca`: 1 = también está en cartel, 2 = solo en el catálogo.
    Las de cartel conservan su ficha; las demás entran sin horarios, con lo que da TMDb."""
    en_cartel = {str(f["tmdb_id"]): k for k, f in films.items() if f.get("tmdb_id")}
    for c in cat:
        tid = str(c["tmdb_id"])
        if tid in en_cartel:
            F[en_cartel[tid]]["ca"] = 1
            continue
        gs = c.get("generos") or []
        g = (gs[0] + (" y " + gs[1].lower() if len(gs) > 1 else "")) if gs else ""
        v = dict(t=c["titulo"], g=g, d=" y ".join(c.get("directores") or []), m=c.get("duracion"), y=c.get("anio"),
                 n=[[str(c["score"]).replace(".", ","), "de 10 en TMDB", f"https://www.themoviedb.org/movie/{tid}"]] if c.get("score") else [],
                 e=(temas({"titulo": c["titulo"], "genero": g}) or [None])[0],
                 lb=f"https://letterboxd.com/tmdb/{tid}/", im=c.get("imdb_id"),
                 p=[[p["nombre"], p["url"]] for p in c.get("plataformas") or []],
                 po=c.get("poster") if afiches else None,
                 w=[tid, c.get("anio"), c.get("titulo_en"), c.get("titulo_original"), c.get("titulo_local")], ca=2)
        F["cat:" + tid] = {k: x for k, x in v.items() if x not in (None, "", [])}
        F["cat:" + tid]["h"] = {}


def _bloque_watchlist():
    """El lector de la lista de Letterboxd ya probado (tests/js/watchlist.test.js), sin copiarlo a mano."""
    app = APP.read_text(encoding="utf-8")
    ini = app.index("var WL=(function(){")
    return app[ini:app.index("CF.WL=WL;", ini)]


def pagina(dataset, notas=None):
    if notas is None:
        notas = json.loads(NOTAS.read_text(encoding="utf-8")) if NOTAS.exists() else {}
    datos = json.dumps(armar(dataset, notas), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return (PLANTILLA.read_text(encoding="utf-8").replace("/*WATCHLIST*/", _bloque_watchlist(), 1).replace("/*DATA*/", datos, 1))


if __name__ == "__main__":
    origen, destino = map(pathlib.Path, sys.argv[1:3])
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(pagina(json.loads(origen.read_text(encoding="utf-8"))), encoding="utf-8")
    print(f"{destino} {destino.stat().st_size} bytes")
