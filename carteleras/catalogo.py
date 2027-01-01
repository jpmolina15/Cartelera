"""Catálogo «En casa»: películas que no dependen de la cartelera, con dónde verlas en la Argentina.

Primera versión: la semilla es una watchlist exportada de Letterboxd (`data/watchlist.csv`,
columnas Date, Name, Year, Letterboxd URI). Cada película se busca en TMDb por título y año
con las mismas reglas que la cartelera (`tmdb.elegir`: título igual y año ±1; sin match es
mejor que match equivocado) y se guarda en `data/catalogo-cache.json`.

Ritmo bajo con TMDb:
- Película nueva: 1 búsqueda + 1 ficha (una sola vez).
- Las plataformas cambian: cada corrida vuelve a pedir la ficha de las `max_refresco` entradas
  más viejas con más de `dias_refresco` días. El resto sale de la caché, sin pedidos.
- Lo que no se encontró se reintenta recién a los `dias_reintento` días.
Sin token no hay pedidos: se usa lo que haya en la caché.
"""
import csv
import datetime
import pathlib
import re
from concurrent.futures import ThreadPoolExecutor

from . import tmdb
from .scores import norm

RAIZ = pathlib.Path(__file__).resolve().parent.parent
SEMILLA = RAIZ / "data" / "watchlist.csv"
CACHE_RUTA = RAIZ / "data" / "catalogo-cache.json"
CAMPOS = ("tmdb_id", "titulo", "titulo_en", "titulo_original", "titulo_local", "anio", "score", "generos",
          "imdb_id", "plataformas", "directores", "duracion", "poster")


def leer_csv(ruta):
    """[{clave, titulo, anio}] en el orden del archivo, sin repetidos. [] si no existe o no es un export."""
    try:
        with open(ruta, encoding="utf-8-sig", newline="") as fh:
            filas = list(csv.DictReader(fh))
    except (OSError, UnicodeDecodeError, csv.Error):
        return []
    out, vistos = [], set()
    for r in filas:
        titulo = (r.get("Name") or "").strip()
        anio = (r.get("Year") or "").strip()
        if not titulo:
            continue
        clave = (r.get("Letterboxd URI") or "").strip() or f"{norm(titulo)}|{anio}"
        if clave not in vistos:
            vistos.add(clave)
            out.append({"clave": clave, "titulo": titulo, "anio": anio if re.fullmatch(r"\d{4}", anio) else ""})
    return out


def _entrada(info, hoy):
    return {"tmdb_id": info["tmdb_id"], "titulo": info["titulo_local"] or info["titulo_en"] or info["titulo_original"],
            "titulo_en": info["titulo_en"], "titulo_original": info["titulo_original"], "titulo_local": info["titulo_local"],
            "anio": info["anio_tmdb"], "score": tmdb._score(info), "generos": info.get("generos_tmdb") or [],
            "imdb_id": info.get("imdb_id"), "plataformas": info.get("plataformas") or [],
            "directores": (info.get("directores") or [])[:2], "duracion": info.get("duracion"),
            "poster": info.get("poster"), "fecha": hoy}


def _buscar(cl, fila, hoy):
    """Entrada nueva para una fila del CSV, o la marca de «no se encontró»."""
    f = {"titulo": fila["titulo"], "original": None, "anio": fila["anio"], "director": "", "genero": ""}
    qs = tmdb.consultas(f)
    qnorm = {norm(q) for q in qs} - {""}
    cands = tmdb.buscar(cl, qs[0]) if qs else []
    elegido = tmdb.elegir(cl, f, cands, qnorm) if cands and not cl.invalido else None
    if not elegido and qs and fila["anio"] and not cl.invalido:
        # Letterboxd nombra en inglés: segundo intento con los títulos en inglés y el año de estreno.
        status, d = cl.pedir("/search/movie", {"query": qs[0], "language": "en-US", "include_adult": "false",
                                               "page": 1, "primary_release_year": fila["anio"]})
        otros = [r for r in (d or {}).get("results") or [] if isinstance(r, dict) and r.get("id")] if status == 200 else []
        elegido = tmdb.elegir(cl, f, otros, qnorm) if otros else None
    if cl.invalido:
        return None
    if not elegido:
        return {"sin_match": True, "titulo": fila["titulo"], "anio": fila["anio"], "fecha": hoy}
    return _entrada(elegido[0], hoy)


def _dias(e, hoy):
    try:
        return (datetime.date.fromisoformat(hoy) - datetime.date.fromisoformat(e.get("fecha") or "")).days
    except ValueError:
        return 10 ** 6


def actualizar(filas, cache, token, pedir=None, hoy=None, max_nuevas=500, max_refresco=60, dias_refresco=7,
               dias_reintento=30, workers=4):
    """Completa y refresca `cache` (se muta) para las `filas`. Devuelve stats. Nunca imprime el token."""
    hoy = hoy or datetime.date.today().isoformat()
    stats = {"total": len(filas), "nuevas": 0, "refrescadas": 0, "pedidos": 0, "invalido": False}
    if token:
        cl = tmdb.Cliente(token, pedir)
        nuevas = [f for f in filas if f["clave"] not in cache
                  or (cache[f["clave"]].get("sin_match") and _dias(cache[f["clave"]], hoy) >= dias_reintento)][:max_nuevas]
        viejas = sorted((f for f in filas if cache.get(f["clave"], {}).get("tmdb_id")
                         and _dias(cache[f["clave"]], hoy) >= dias_refresco),
                        key=lambda f: cache[f["clave"]].get("fecha") or "")[:max_refresco]

        def refrescar(f):
            info = tmdb.ficha(cl, cache[f["clave"]]["tmdb_id"])
            return _entrada(info, hoy) if info else None

        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            for f, e in zip(nuevas, list(ex.map(lambda f: _buscar(cl, f, hoy), nuevas))):
                if e:
                    cache[f["clave"]] = e
                    stats["nuevas"] += 1
            for f, e in zip(viejas, list(ex.map(refrescar, viejas))):
                if e:
                    cache[f["clave"]] = e
                    stats["refrescadas"] += 1
        stats["pedidos"], stats["invalido"] = cl.pedidos, cl.invalido
    stats["sin_match"] = [f["titulo"] for f in filas if cache.get(f["clave"], {}).get("sin_match")]
    stats["pendientes"] = sum(1 for f in filas if f["clave"] not in cache)
    return stats


def entradas(filas, cache):
    """Las películas encontradas, en el orden de la lista y sin repetir la misma de TMDb."""
    out, vistos = [], set()
    for f in filas:
        e = cache.get(f["clave"]) or {}
        if e.get("tmdb_id") and e["tmdb_id"] not in vistos:
            vistos.add(e["tmdb_id"])
            out.append({c: e.get(c) for c in CAMPOS})
    return out


def armar(semilla=SEMILLA, cache_ruta=CACHE_RUTA, token="", pedir=None, hoy=None):
    """-> (lista de películas del catálogo, stats | None). Sin archivo de semilla no hay catálogo."""
    filas = leer_csv(semilla)
    if not filas:
        return [], None
    cache = tmdb.cargar_cache(cache_ruta)
    stats = actualizar(filas, cache, token, pedir=pedir, hoy=hoy)
    if token and not stats["invalido"]:
        tmdb.guardar_cache(cache, cache_ruta)
    lista = entradas(filas, cache)
    stats["con_id"] = len(lista)
    stats["con_plataforma"] = sum(1 for e in lista if e["plataformas"])
    return lista, stats
