#!/usr/bin/env python3
"""Releva las salas del padron (data/salas.json) y genera la web.

    python3 run.py [--salida salida/cartelera.html] [--sin-puntajes] [--json salida/datos.json] [--publicar public]

Sólo usa la biblioteca estándar. Imprime al final un resumen en una línea por
sala para que la rutina pueda contarlo en la notificación.
"""
import argparse
import datetime
import json
import pathlib
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from carteleras import http, tmdb, unify, vista
from carteleras import salas as salas_mod
from carteleras.render import render
from carteleras import catalogo
from carteleras.sources import atlas, cinemark, linda, multiplex, rt, showcase, unica

RAIZ = pathlib.Path(__file__).resolve().parent
VENTANA = 5  # dias: la fecha de Buenos Aires de la corrida + 4


def _unica(cfg, hoy):
    if cfg.get("modo") == "semanal":
        return unica.semanal(cfg["url"])
    return unica.diario(cfg["url"], hoy)


# Despacho explicito por fuente: cada sala del padron dice cual usa y con que parametros.
# (sala, hoy) -> datos crudos. Una fuente que no esta aca es un error, no un caso por defecto.
RELEVAR = {"cinemark": lambda cfg, hoy: cinemark.funciones(cfg["slug"]),
           "atlas": lambda cfg, hoy: atlas.cartelera(complejo=cfg["complejo"]),
           "unica": _unica,
           # Multiplex se pide por complejo y dia: se piden solo las noches de la ventana.
           "multiplex": lambda cfg, hoy: multiplex.cartelera(cfg["complejo"], cfg.get("url", multiplex.URL), ventana(hoy)),
           "showcase": lambda cfg, hoy: showcase.cartelera(cfg.get("url", showcase.URL), hoy),
           # Linda se pide una sola vez por corrida (linda.todos memoriza); cada sala toma los de su sede.
           "linda": lambda cfg, hoy: linda.de_sede(linda.todos(tz_ba()), cfg["sede"])}


def vacio(sala):
    """Lo que devuelve una fuente caida, con la forma que espera unify."""
    if sala["fuente"] == "cinemark":
        return {}
    if sala["fuente"] == "unica":
        if (sala["cfg"] or {}).get("modo") == "semanal":
            return {"encabezado": None, "peliculas": []}
        return {"cerrado_hoy": False, "peliculas": []}
    return []


def resumen_linda(salas, films):
    """Línea de resumen de Linda y avisos (lista). (texto, avisos) o (None, [])."""
    cfgs = [s for s in salas if s["fuente"] == "linda"]
    if not cfgs or "r" not in linda._MEMO:
        return None, []
    r = linda._MEMO["r"]
    sedes = [s["cfg"]["sede"] for s in cfgs]
    sin = linda.sin_sala(r, sedes)
    ids = {s["id"] for s in cfgs}
    ciclos = [f for f in films.values() if f.get("tipo") == "ciclo"]
    desg = [f for f in films.values() if f.get("tipo") != "ciclo" and f.get("ciclo")]
    directas = [f for f in films.values() if f.get("tipo") != "ciclo" and not f.get("ciclo") and set(f["cines"]) & ids
                and all(c in ids for c in f["cines"])]
    nf = lambda fl: sum(len(h) for f in fl for c, dias in f["cines"].items() if c in ids for h in dias.values())
    txt = (f"linda: eventos_cine={r['cine']} recibidos={r['recibidos']}/{r['total']} ciclos={len(ciclos)} "
           f"funciones_ciclo={nf(ciclos)} peliculas_desglosadas={len(desg)} funciones_desglose={nf(desg)} "
           f"peliculas_directas={len(directas)} funciones_directas={nf(directas)}")
    avisos = []
    if not linda.completo(r):
        avisos.append("ATENCION linda_incompleta")
    if sin:
        txt += " linda_sin_sala=" + ",".join(f"{k}({n})" for k, n in sorted(sin.items()))
    return txt, avisos


def hay_datos(sala, datos):
    if isinstance(datos, dict) and "peliculas" in datos:
        return bool(datos["peliculas"])
    return bool(datos)


def relevar(sala, hoy):
    """(sala_efectiva, datos). Si la fuente principal viene vacia y el padron declara un
    `respaldo` (Atlas Caballito: API -> unica), se usa y la sala pasa a su alcance y
    cobertura (dia / parcial)."""
    resp = (sala["cfg"] or {}).get("respaldo")
    try:
        datos = RELEVAR[sala["fuente"]](sala["cfg"], hoy)
    except Exception as e:
        if not resp:
            raise
        print(f"ERROR: {sala['id']}: {type(e).__name__}: {e}", file=sys.stderr)
        datos = vacio(sala)
    if resp and not hay_datos(sala, datos):
        print(f"  {sala['id']}: {sala['fuente']} vacio, uso el respaldo {resp['fuente']}", flush=True)
        sala = dict(sala, fuente=resp["fuente"], cfg=resp["cfg"],
                    alcance=resp.get("alcance", sala["alcance"]),
                    cobertura=resp.get("cobertura", sala["cobertura"]))
        datos = RELEVAR[sala["fuente"]](sala["cfg"], hoy)
    return sala, datos


def tz_ba():
    """Zona de Buenos Aires; respaldo UTC-3 fijo si no hay zoneinfo."""
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("America/Argentina/Buenos_Aires")
    except Exception:
        return datetime.timezone(datetime.timedelta(hours=-3))


def ahora_ba():
    return datetime.datetime.now(tz_ba()).strftime("%d/%m/%Y %H:%M")


def hoy_ba():
    """Fecha de Buenos Aires: la que se le asigna a las fuentes «solo hoy»."""
    return datetime.datetime.now(tz_ba()).date()


def ventana(hoy):
    """['YYYY-MM-DD'] desde la fecha de BA hasta +4 dias; no depende de ninguna fuente."""
    return [(hoy + datetime.timedelta(days=i)).isoformat() for i in range(VENTANA)]


ENVOLTURA_ANTES = ('<!doctype html><html lang="es"><head><meta charset="utf-8">'
                   '<meta name="viewport" content="width=device-width,initial-scale=1">'
                   '<meta name="robots" content="noindex"><title>jpelis</title></head><body>\n')
ENVOLTURA_DESPUES = "\n</body></html>\n"


def publicar(html, carpeta, completo=False):
    """Escribe carpeta/index.html: documento completo que envuelve el HTML de la corrida.
    `completo`: el HTML ya es un documento entero (diseño jpelis). Devuelve los bytes escritos. Se escribe al final para no dejar un archivo a medias."""
    destino = pathlib.Path(carpeta)
    destino.mkdir(parents=True, exist_ok=True)
    doc = html if completo else ENVOLTURA_ANTES + html + ENVOLTURA_DESPUES
    tmp = destino / "index.html.tmp"
    tmp.write_text(doc, encoding="utf-8")
    tmp.replace(destino / "index.html")
    return len(doc.encode("utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--salida", default=str(RAIZ / "salida" / "cartelera.html"))
    ap.add_argument("--json", default=str(RAIZ / "salida" / "datos.json"))
    ap.add_argument("--publicar", metavar="DIR", default=None,
                    help="ademas escribe DIR/index.html (documento completo para Vercel); "
                         "no escribe si no hubo salas con funciones")
    ap.add_argument("--diseno", choices=("anterior", "jpelis"), default="jpelis",
                    help="pantalla que se genera; «jpelis» (carteleras/vista.py) es la publicada; «anterior» vuelve a la de antes")
    ap.add_argument("--sin-puntajes", action="store_true")
    ap.add_argument("--cache-tmdb", default=str(tmdb.CACHE_RUTA),
                    help="caché de ids de TMDb (se commitea; sin datos sensibles)")
    ap.add_argument("--catalogo", default=str(catalogo.SEMILLA),
                    help="watchlist.csv exportada de Letterboxd: semilla del catálogo «En casa» (si no existe, no hay catálogo)")
    ap.add_argument("--cache-catalogo", default=str(catalogo.CACHE_RUTA),
                    help="caché del catálogo (ids, títulos y plataformas de TMDb; sin credenciales)")
    ap.add_argument("--afiches-tmdb", action="store_true",
                    help="el catálogo muestra los afiches de TMDb (image.tmdb.org) en vez de los ilustrados")
    ap.add_argument("--diagnostico", action="store_true",
                    help="para cada película sin match de TMDb, imprime los 3 primeros candidatos y por qué se descartaron")
    args = ap.parse_args()
    pathlib.Path(args.salida).parent.mkdir(parents=True, exist_ok=True)

    try:
        salas = salas_mod.cargar()
    except salas_mod.PadronInvalido as e:
        print(f"ERROR: padron de salas invalido: {e}", file=sys.stderr)
        return 1

    t0 = time.time()
    hoy = hoy_ba()
    dias = ventana(hoy)
    crudos, cerradas = [], []
    for sala in salas:
        print(f"relevando {sala['nombre']}...", flush=True)
        try:
            efectiva, datos = relevar(sala, hoy)
        except Exception as e:  # una sala que falla no frena a las demas
            print(f"ERROR: {sala['id']}: {type(e).__name__}: {e}", file=sys.stderr)
            efectiva, datos = sala, vacio(sala)
        if isinstance(datos, dict) and datos.get("cerrado_hoy"):
            cerradas.append(sala["id"])
        crudos.append((efectiva, datos))

    slugs = {r.get("slug_pelicula")
             for sala, datos in crudos if sala["fuente"] == "cinemark"
             for pelis in datos.values() for r in pelis.values()}
    fichas = cinemark.fichas(slugs)

    films = unify.construir(crudos, fichas, dias, hoy.isoformat())

    peliculas = {k: f for k, f in films.items() if f.get("tipo") != "ciclo"}  # los ciclos no van a TMDb ni a RT
    for f in films.values():
        f["score"] = f["tmdb"] = f["match"] = f["verif"] = None
        f["tmdb_id"] = f["titulo_original"] = f["titulo_local"] = None
        f["titulo_en"] = f["anio_tmdb"] = None
        f["rt"] = f["rt_pub"] = f["rt_url"] = None

    tstats, token = None, ""
    if not args.sin_puntajes:
        token = tmdb.token_del_entorno()
        if not token:
            print("ATENCION sin_clave=tmdb", file=sys.stderr)
        print("buscando datos y puntajes en TMDb (API)...", flush=True)
        cache = tmdb.cargar_cache(args.cache_tmdb)
        res, tstats = tmdb.resolver(peliculas, cache, token)
        if tstats["invalido"]:
            print("ATENCION clave_invalida=tmdb", file=sys.stderr)
        for k, v in res.items():
            films[k].update(
                score=v["score"], tmdb=v["tmdb_id"], tmdb_id=v["tmdb_id"],
                match=v["titulo_local"] or v["titulo_en"], verif=v["verif"],
                titulo_original=v["titulo_original"], titulo_local=v["titulo_local"],
                titulo_en=v["titulo_en"], anio_tmdb=v["anio_tmdb"] or None,
                **{c: v.get(c) for c in tmdb.EXTRAS})
        if token and not tstats["invalido"]:
            tmdb.guardar_cache(cache, args.cache_tmdb)
        if args.diagnostico and token and not tstats["invalido"] and tstats["sin_match_claves"]:
            print("--- diagnostico TMDb (sin match) ---")
            for linea in tmdb.diagnosticar(films, tstats["sin_match_claves"], token):
                print("DIAG " + linea)
        print("buscando puntajes en Rotten Tomatoes...", flush=True)
        with ThreadPoolExecutor(max_workers=4) as ex:
            claves = list(peliculas)
            for k, v in zip(claves, ex.map(lambda x: rt.puntaje(films[x]), claves)):
                if v:
                    films[k].update(rt=v["critica"], rt_pub=v["publico"], rt_url=v["url"])

    cat, cstats = [], None
    if not args.sin_puntajes:
        cat, cstats = catalogo.armar(args.catalogo, args.cache_catalogo, token)

    efectivas = [sala for sala, _ in crudos]
    por_sala = {sala["id"]: sum(1 for f in films.values() if sala["id"] in f["cines"])
                for sala in efectivas}
    dias_sala = {sala["id"]: sorted({d for f in films.values() for d in f["cines"].get(sala["id"], {})})
                 for sala in efectivas}
    vacias = [c for c, v in por_sala.items() if v == 0 and c not in cerradas]
    dataset = {"days": dias, "films": films, "relevado": ahora_ba(), "hoy": hoy.isoformat(),
               "salas": {s["id"]: {"nombre": s["nombre"], "corto": s["corto"],
                                   "cadena": s["cadena"], "direccion": s["direccion"],
                                   "barrio": s["barrio"], "comuna": s["comuna"],
                                   "lat": s["lat"], "lon": s["lon"], "url": s["url"],
                                   "fuente": s["fuente"],
                                   "alcance": s["alcance"], "cobertura": s["cobertura"],
                                   "con_datos": por_sala[s["id"]] > 0,
                                   "dias_con_datos": dias_sala[s["id"]]}
                         for s in efectivas},
               "sin_datos": vacias, "catalogo": cat, "afiches_tmdb": bool(args.afiches_tmdb)}
    pathlib.Path(args.json).write_text(
        json.dumps(dataset, ensure_ascii=False, indent=1), encoding="utf-8")
    render_ok = True
    try:
        if args.diseno == "jpelis":
            html = vista.pagina(dataset)
            pathlib.Path(args.salida).write_text(html, encoding="utf-8")
            n = len(html)
        else:
            n = render(dataset, args.salida)
    except Exception as e:
        if not args.publicar:
            raise
        print(f"ERROR: render: {type(e).__name__}: {e}", file=sys.stderr)
        render_ok, n = False, 0

    con_puntaje = sum(1 for f in films.values() if f.get("score"))
    con_rt = sum(1 for f in films.values() if f.get("rt") is not None)
    print("\n--- resumen ---")
    print(f"dias={dias[0]}..{dias[-1]} peliculas={len(peliculas)} ciclos={len(films) - len(peliculas)} "
          f"tmdb={con_puntaje} rt={con_rt}")
    if tstats:
        print(f"tmdb_id={tstats['con_id']}/{tstats['total']} verificadas={tstats['verificadas']} "
              f"cache={tstats['cache']} sin_score_votos={tstats['sin_score_votos']} "
              f"pedidos_tmdb={tstats['pedidos']}")
        if token and tstats["sin_match"]:
            print("sin_tmdb_id=" + " | ".join(tstats["sin_match"]))
    if cstats:
        print(f"catalogo={cstats['con_id']}/{cstats['total']} con_plataforma={cstats['con_plataforma']} "
              f"nuevas={cstats['nuevas']} refrescadas={cstats['refrescadas']} pendientes={cstats['pendientes']} "
              f"sin_match={len(cstats['sin_match'])} pedidos_catalogo={cstats['pedidos']}")
    for sala in efectivas:
        c = sala["id"]
        print(f"{c}={por_sala[c]} dias={len(dias_sala[c])} alcance={sala['alcance']} "
              f"cobertura={sala['cobertura']} fuente={sala['fuente']}")
    txt_linda, avisos_linda = resumen_linda(efectivas, films)
    if txt_linda:
        print(txt_linda)
    if cerradas:
        print("cerrado_hoy=" + ",".join(cerradas))
    print(f"html={args.salida} bytes={n}")
    if args.publicar:
        if render_ok and any(v > 0 for v in por_sala.values()):
            nb = publicar(pathlib.Path(args.salida).read_text(encoding="utf-8"), args.publicar,
                          completo=args.diseno == "jpelis")
            print(f"publicado={pathlib.Path(args.publicar) / 'index.html'} bytes={nb}")
        else:
            print("ATENCION no_publicado", file=sys.stderr)
    print(f"pedidos_http={http.PEDIDOS} duracion={time.time() - t0:.0f}s")
    # Una sala en cero casi siempre significa que cambio el sitio o el dominio
    # quedo fuera de la lista blanca, no que no haya funciones.
    for a in avisos_linda:
        print(a, file=sys.stderr)
    if vacias:
        print("ATENCION sin_datos=" + ",".join(vacias), file=sys.stderr)
    # Cero puntajes con películas en cartel es el mismo síntoma: el proveedor
    # cambió o empezó a responder un desafío de bots, no que nadie las votó.
    if not args.sin_puntajes and peliculas:
        for prov, n_ok in (("tmdb", con_puntaje), ("rt", con_rt)):
            # Sin token (o token inválido) ya se avisó sin_clave / clave_invalida.
            if prov == "tmdb" and (not token or tstats["invalido"]):
                continue
            if n_ok == 0:
                print(f"ATENCION sin_puntajes={prov}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
