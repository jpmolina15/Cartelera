"""Multiplex (multiplex.com.ar): Belgrano y Lavalle.

Desde el rediseño del sitio (observado el 1/1/2027) la home ya no embebe la programación.
Ahora se arma con dos cosas:

1. La home (un pedido por corrida, compartido por las dos salas): da el código de cada
   complejo (`<div class="v2-ctab" data-cod="182"> Belgrano`) y el título de cada película
   (`<div class="v2-mcard " data-cod="205">` + `alt` del afiche).
2. `/Cartelera/HorariosPorComplejo?codComplejo=182&fecha=YYYY-MM-DD`: el mismo pedido que
   hace la página al elegir complejo y día (un pedido por complejo y día, JSON de ~8 KB).
   No está bajo `/api/`, que es lo que bloquea su robots.txt.

    {"peliculas": [{"codPelicula": 205, "grupos": [{"tecnologiaNombre": "2D Xtremo",
      "idioma": "Subtitulada", "funciones": [{"horaComienzoOriginal": "13:30",
      "horaComienzoAjustada": "14:00", "mismoDia": false, "codFuncion": 229826}]}]}]}

- La hora de la función es `horaComienzoOriginal` (la «ajustada» es el límite de venta).
- El pedido devuelve la «noche de cine» de esa fecha: las trasnoches (antes de las 04:00)
  cuentan en esa noche. Las marcadas `mismoDia` son de la madrugada de ese día, o sea de la
  noche anterior: se anotan en el día anterior. Se deduplica por `codFuncion`.
- `fmt` queda crudo en mayúsculas («2D XTREMO», «4D + 3D INFINITY VISION»...), salvo el 2D
  común que queda vacío. Idioma: Español -> D, Subtitulada -> S.
- Ritmo bajo: los pedidos de horarios van espaciados (`ESPACIAR` segundos).
"""
import datetime
import html
import json
import re
import urllib.parse

from ..http import get

URL = "https://multiplex.com.ar/"
HORARIOS = "/Cartelera/HorariosPorComplejo"
ESPACIAR = 1
_MEMO = {}  # url -> home parseada: las dos salas salen de la misma home


def _lang(i):
    i = (i or "").strip().lower()
    return "S" if i.startswith("subt") else ("D" if i.startswith(("espa", "cast")) else "")


def parsear_home(pagina):
    """{'complejos': {'Multiplex Belgrano': '182', ...}, 'titulos': {'205': 'AVENGERS:DOOMSDAY', ...}}"""
    complejos = {}
    for cid, nombre in re.findall(r'<div class="v2-ctab[^"]*"\s+data-cod="(\d+)"[^>]*>\s*([^<]*?)\s*<', pagina):
        nombre = html.unescape(nombre).strip()
        if cid != "0" and nombre:
            complejos[f"Multiplex {nombre}"] = cid
    titulos = {}
    for trozo in re.split(r'<div class="v2-mcard\b', pagina)[1:]:
        cod = re.match(r'[^>]*?data-cod="(\d+)"', trozo)
        alt = re.search(r'<img class="v2-mpbg"[^>]*?\balt="([^"]*)"', trozo)
        if cod and alt and html.unescape(alt.group(1)).strip():
            titulos.setdefault(cod.group(1), html.unescape(alt.group(1)).strip())
    return {"complejos": complejos, "titulos": titulos}


def parsear_horarios(cuerpo, fecha, complejo, titulos):
    """Funciones de la respuesta de HorariosPorComplejo para la noche `fecha` ('YYYY-MM-DD').
    [{complejo, dia, h, fmt, lang, titulo, id}]. Levanta ValueError si no es el JSON esperado."""
    try:
        data = json.loads(cuerpo)
    except (json.JSONDecodeError, TypeError):
        raise ValueError("multiplex: la respuesta de horarios no es JSON (sin red o desafío de bots)")
    peliculas = data if isinstance(data, list) else (data or {}).get("peliculas")
    if not isinstance(peliculas, list):
        raise ValueError("multiplex: la respuesta de horarios no trae «peliculas»")
    anterior = (datetime.date.fromisoformat(fecha) - datetime.timedelta(days=1)).isoformat()
    out = []
    for p in peliculas:
        titulo = titulos.get(str(p.get("codPelicula")), "")
        if not titulo:
            continue  # sin título en la home no se puede nombrar: mejor faltar que inventar
        for g in p.get("grupos") or []:
            fmt = re.sub(r"\s+", " ", g.get("tecnologiaNombre") or "").strip().upper()
            for f in g.get("funciones") or []:
                hora = f.get("horaComienzoOriginal") or ""
                if f.get("codFuncion") is None or not re.match(r"\d{1,2}:\d{2}$", hora):
                    continue
                out.append({"complejo": complejo, "dia": anterior if f.get("mismoDia") else fecha,
                            "h": hora.zfill(5), "fmt": "" if fmt == "2D" else fmt,
                            "lang": _lang(g.get("idioma")), "titulo": titulo, "id": str(f["codFuncion"])})
    return out


def cartelera(nombre, url=URL, dias=()):
    """Funciones del complejo cuya etiqueta es `nombre` para las noches `dias` (['YYYY-MM-DD']).
    Levanta ValueError si la home no trae complejos (sin red o desafío de Cloudflare), si no
    está esa etiqueta o si ningún día respondió con el JSON esperado."""
    if url not in _MEMO:
        _MEMO[url] = parsear_home(get(url))
    p = _MEMO[url]
    if not p["complejos"]:
        raise ValueError("multiplex: la página no trae complejos (sin red o desafío de bots)")
    if nombre not in p["complejos"]:
        raise ValueError(f"multiplex: no hay un complejo llamado {nombre!r} (hay {sorted(p['complejos'])})")
    cid = p["complejos"][nombre]
    funciones, vistos, errores = [], set(), []
    for dia in dias:
        pedido = urllib.parse.urljoin(url, HORARIOS) + f"?codComplejo={cid}&fecha={dia}"
        try:
            del_dia = parsear_horarios(get(pedido, espaciar=ESPACIAR), dia, cid, p["titulos"])
        except ValueError as e:
            errores.append(str(e))
            continue
        for f in del_dia:
            # Una función mixta está en dos grupos y una trasnoche puede venir en dos pedidos.
            if f["id"] not in vistos:
                vistos.add(f["id"])
                funciones.append(f)
    if dias and len(errores) == len(dias):
        raise ValueError(errores[0])
    return funciones
