"""Agenda cultural del Gobierno de la Ciudad («Linda»): cine de autor (Sala Lugones, MALBA,
CC Recoleta, CC 25 de Mayo, festivales). Un solo pedido por corrida trae todos los eventos;
se filtra por la etiqueta «Cine». Licencia CC BY 2.5 AR (atribución en el pie de la web).

Linda nombra el ciclo o evento, no cada película. Funciones = un elemento de `fechasDelEvento`
(ISO en UTC) pasado a la hora de Buenos Aires; `horarios` NO se usa (es un resumen por día de
semana y cruzarlo inventa funciones). Cuando `componentes` trae el desglose por película
(«<details><summary>Viernes 6 de noviembre</summary> ... A las 15 horas ... Título<br>(Original;
país; año)<br>Dirección: ...»), cada película cuya fecha y hora coincide con una función pasa a
ser una función de esa película. El parser es tolerante: si algo no se entiende, queda el ciclo.
"""
import datetime
import html
import json
import re
import unicodedata

from .. import http

URL = "https://linda.buenosaires.gob.ar/api/frontend/events/filter"
BASE_WEB = "https://buenosaires.gob.ar"

_MEMO = {}  # un solo pedido por corrida


def reiniciar():
    _MEMO.clear()


def pedir(url=URL):
    """(eventos, total) de un solo pedido. Si falla, ([], None). Nunca levanta."""
    try:
        d = json.loads(http.get(url, timeout=60, retries=1) or "null")
    except ValueError:
        d = None
    if not isinstance(d, dict) or not isinstance(d.get("events"), list):
        return [], None
    pag = d.get("pagination")
    total = pag.get("total") if isinstance(pag, dict) else None
    return d["events"], total


def todos(tz, url=URL):
    """Memoriza el pedido y devuelve {'eventos': [...parseados], 'total': n, 'recibidos': n, 'cine': n}."""
    if "r" not in _MEMO:
        crudos, total = pedir(url)
        _MEMO["r"] = {"eventos": eventos(crudos, tz), "total": total, "recibidos": len(crudos),
                      "cine": len(eventos_cine(crudos))}
    return _MEMO["r"]


def completo(r):
    return r["total"] is not None and r["recibidos"] == r["total"]


# ---------------------------------------------------------------- texto

def _norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", s.lower())).strip()


def _lineas(fragmentos):
    """HTML -> lista de líneas de texto sin vacías (br, p, h*, details y summary cortan línea)."""
    t = "\n".join(fragmentos)
    t = re.sub(r"(?i)<\s*(br|/p|/h\d|/summary|/details|/blockquote|/li|hr)\b[^>]*>|<\s*(p|details|summary|h\d|li)\b[^>]*>",
               "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", "", t)).replace("\xa0", " ")
    out = []
    for ln in t.split("\n"):
        ln = re.sub(r"\s+", " ", ln).strip()
        if ln:
            out.append(ln)
    return out


def _corto(s, n=200):
    s = _lineas([s or ""])
    s = " ".join(s)
    if len(s) <= n:
        return s
    corte = s[:n].rsplit(" ", 1)[0].rstrip(" ,;:.")
    return corte + "…"


# ---------------------------------------------------------------- fechas

def a_ba(iso, tz):
    """'2026-11-01T02:59:00.000Z' (UTC) -> ('2026-10-31', '23:59') en hora de Buenos Aires."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})", iso or "")
    if not m:
        return None
    y, mo, d, h, mi = (int(x) for x in m.groups())
    dt = datetime.datetime(y, mo, d, h, mi, tzinfo=datetime.timezone.utc).astimezone(tz)
    return dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M")


MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
         "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}
_DIA = re.compile(r"^(?:lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo)\s+(\d{1,2})\s*[°º]?"
                  r"(?:\s+de\s+([a-záéíóú]+))?", re.I)
_HORA = re.compile(r"\ba las\s+(\d{1,2})(?:\s*[.:]\s*(\d{2}))?", re.I)
_ANIO = re.compile(r"\b((?:18|19|20)\d{2})\b")
_ES_DOMICILIO = re.compile(r"\b(av\.?|avenida|calle|piso|sala)\b|\d", re.I)


def _hora(m):
    return "%02d:%02d" % (int(m.group(1)), int(m.group(2) or 0))


def _director(ln):
    """Texto tras «Dirección:» o None si es un domicilio («Dirección: Av. Corrientes 1530»)."""
    m = re.match(r"^direcci[oó]n\s*:\s*(.+)$", ln, re.I)
    if not m:
        return None
    d = m.group(1).strip().rstrip(".").strip()
    if not d or len(d) > 120 or _ES_DOMICILIO.search(d):
        return None
    return d


def _parentesis(ln):
    """'(Street Angel; EE.UU; 1928)' -> (original|None, año|None). Sin ';' no hay título original."""
    m = re.match(r"^\((.+?)\)\.?$", ln)
    if not m:
        return None
    inner = m.group(1)
    segs = [s.strip() for s in inner.split(";")]
    anios = _ANIO.findall(inner)
    return (segs[0] if len(segs) >= 2 and segs[0] else None), (anios[-1] if anios else None)


def desglose(componentes):
    """Películas del desglose: [{'mes': int|None, 'dia': int, 'h': 'HH:MM', 'titulo', 'original',
    'anio', 'director'}]. Tolerante: lo que no entiende lo ignora. Nunca levanta."""
    try:
        return _desglose(componentes)
    except Exception:
        return []


def _desglose(componentes):
    lns = _lineas(componentes or [])
    dia = mes = hora = None
    out = []
    for i, ln in enumerate(lns):
        md = _DIA.match(ln)
        if md:
            dia = int(md.group(1))
            nom = (md.group(2) or "").lower()
            mes = MESES.get(nom, mes if not nom else None)
            hora = None
            mh = _HORA.search(ln)
            if mh:
                hora = _hora(mh)
            continue
        if re.match(r"^a las\b", ln, re.I):
            mh = _HORA.match(ln)
            if mh:
                hora = _hora(mh)
            continue
        director = _director(ln)
        if director is None or dia is None or hora is None:
            continue
        par = _parentesis(lns[i - 1]) if i >= 1 else None
        if not par:  # sin «(original; país; año)» no es una ficha de película (ej. «DCP» antes de Dirección)
            continue
        titulo = lns[i - 2] if i >= 2 else ""
        if (not titulo or len(titulo) > 120 or _DIA.match(titulo) or re.match(r"^a las\b", titulo, re.I)
                or titulo.startswith("(")):
            continue
        out.append({"mes": mes, "dia": dia, "h": hora, "titulo": titulo.strip(" .*"),
                    "original": par[0], "anio": par[1],
                    "director": director})
    return out


def ficha_unica(componentes):
    """Si todo el texto tiene una única ficha («Dirección:» una sola vez) -> {'director','anio'}; si no, None."""
    lns = _lineas(componentes or [])
    dirs = [(i, _director(ln)) for i, ln in enumerate(lns)]
    dirs = [(i, d) for i, d in dirs if d]
    if len(dirs) != 1:
        return None
    i, d = dirs[0]
    anio = None
    for ln in lns[:i][::-1]:
        m = re.match(r"^[^\d()]{3,40}[,–—-]\s*((?:18|19|20)\d{2})\s*$", ln)
        if m:
            anio = m.group(1)
            break
    return {"director": d, "anio": anio}


# ---------------------------------------------------------------- eventos

def eventos_cine(crudos):
    return [e for e in crudos if isinstance(e, dict)
            and any(_norm(x) == "cine" for x in (e.get("etiquetas") or []) if isinstance(x, str))]


def _sede(e):
    u = e.get("ubicacion")
    return (u.get("titulo") or "").strip() if isinstance(u, dict) else ""


def sede_es(titulo, sede):
    """¿El título de ubicación de Linda es la sede del padrón? «CCR | Centro Cultural Recoleta» vale."""
    if not titulo or not sede:
        return False
    s = _norm(sede)
    return any(_norm(p) == s for p in [titulo] + titulo.split("|"))


def _entradas(e):
    for b in e.get("botonesSidebar") or []:
        if isinstance(b, dict) and _norm(b.get("title")) == "entradas" and isinstance(b.get("uri"), str) \
                and b["uri"].startswith("https://"):
            return b["uri"]
    return None


def _pagina(e):
    pa = e.get("pathAlias")
    if isinstance(pa, str) and pa.startswith("/"):
        return BASE_WEB + pa
    return None


def parsear(e, tz):
    """Evento crudo de Linda -> dict listo para unify, o None si no tiene título o funciones."""
    titulo = (e.get("title") or "").strip()
    if not titulo:
        return None
    comps = [c for c in (e.get("componentes") or []) if isinstance(c, str)]
    desg = desglose(comps)
    por_fecha = {}
    for p in desg:
        por_fecha.setdefault((p["dia"], p["h"]), []).append(p)
    funs, vistas = [], set()
    for iso in e.get("fechasDelEvento") or []:
        f = a_ba(iso, tz)
        if not f or f in vistas:
            continue
        vistas.add(f)
        d = int(f[0][8:10])
        cand = [p for p in por_fecha.get((d, f[1]), []) if p["mes"] in (None, int(f[0][5:7]))]
        # Dos películas en la misma función no se pueden asignar: queda como ciclo.
        peli = cand[0] if len({c["titulo"] for c in cand}) == 1 else None
        funs.append({"dia": f[0], "h": f[1],
                     "p": {k: peli[k] for k in ("titulo", "original", "anio", "director")} if peli else None})
    funs.sort(key=lambda x: (x["dia"], x["h"]))
    u = ficha_unica(comps)
    return {"slug": e.get("slug") or _norm(titulo).replace(" ", "-"), "titulo": titulo, "sede": _sede(e),
            "url": _pagina(e), "entradas": _entradas(e), "sinopsis": _corto(e.get("description")),
            "funciones": funs,
            "unica": ({"titulo": titulo, **u} if u else None)}


def eventos(crudos, tz):
    """Eventos de cine parseados. «Entradas» que repiten varios eventos distintos se descartan:
    es el error observado en Linda (Imamura y El joven Frankenstein apuntan a otro evento)."""
    cine = eventos_cine(crudos)
    cuenta = {}
    for e in cine:
        u = _entradas(e)
        if u:
            cuenta[u] = cuenta.get(u, 0) + 1
    out = []
    for e in cine:
        try:
            p = parsear(e, tz)
        except Exception:
            p = None
        if p:
            if p["entradas"] and cuenta.get(p["entradas"], 0) > 1:
                p["entradas"] = None
            out.append(p)
    return out


def de_sede(r, sede):
    """Eventos parseados de una sede del padrón (cfg.sede)."""
    return [e for e in r["eventos"] if sede_es(e["sede"], sede)]


def sin_sala(r, sedes):
    """{sede_de_linda: cantidad} de eventos de cine cuya sede no está en `sedes` (las del padrón)."""
    out = {}
    for e in r["eventos"]:
        if not any(sede_es(e["sede"], s) for s in sedes):
            k = e["sede"] or "(sin sede)"
            out[k] = out.get(k, 0) + 1
    return out
