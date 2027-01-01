"""Showcase Belgrano (todoshowcase.com/cartelera/belgrano).

HTML del lado del servidor (rediseño observado el 1/1/2027). La página trae un selector
de días (`selector-dias`) y la cartelera del día activo (`<ul class="cartelera-dia">`),
un `<li>` por película:

    <h3><a href="/pelicula/6137/...">Avengers: doomsday</a></h3>
    <p class="datos">SP · 165 min · Acción</p>
    <a class="hora" href="...&date=2027-01-01&..." data-formato="2D · Subtitulada Infinity Vision">19:20</a>

- Cada horario dice su formato, idioma y sala especial en `data-formato`.
- Se lee solo el día activo (un pedido por corrida). `cartelera` verifica que ese día sea
  el de la corrida: si no coincide es un error, no se le cuelgan horarios de otra fecha.
- Ya no hay sinopsis en esta página.
"""
import html
import re

from ..http import get

URL = "https://www.todoshowcase.com/cartelera/belgrano"
_LANG = {"subtitulado": "S", "subtitulada": "S", "castellano": "D", "doblado": "D", "doblada": "D",
         "español": "D", "espanol": "D"}


def _texto(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<[^>]+>", " ", s))).strip()


def _formato(crudo):
    """«2D · Subtitulada Infinity Vision» -> (fmt, lang). El 2D común queda vacío."""
    partes = [x.strip() for x in html.unescape(crudo or "").split("·")]
    base = partes[0].upper()
    resto = " ".join(partes[1:]).split()
    lang = _LANG.get(resto[0].lower(), "") if resto else ""
    extra = " ".join(resto[1:] if lang else resto).upper()
    fmt = f"{base} {extra}".strip()
    return ("" if fmt == "2D" else fmt), lang


def dia_activo(pagina):
    """'YYYY-MM-DD' del día que muestra la página, o None si no se puede leer."""
    for a in re.findall(r"<a\b[^>]*>", pagina):
        if re.search(r'class="[^"]*\bdia\b[^"]*\bactivo\b', a):
            m = re.search(r"[?&]dia=(\d{4}-\d{2}-\d{2})", html.unescape(a))
            if m:
                return m.group(1)
    return None


def parsear(pagina):
    """[{titulo, duracion, clasificacion, sinopsis, funciones: [{h, fmt, lang}]}]"""
    m = re.search(r'<ul class="cartelera-dia">(.*?)</ul>', pagina, re.S)
    out = []
    for b in re.split(r"<li\b[^>]*>", m.group(1) if m else "")[1:]:
        t = re.search(r"<h3[^>]*>(.*?)</h3>", b, re.S)
        titulo = _texto(t.group(1)) if t else ""
        if not titulo:
            continue
        d = re.search(r'<p class="datos">(.*?)</p>', b, re.S)
        datos = [x.strip() for x in _texto(d.group(1)).split("·")] if d else []
        dur = next((re.match(r"(\d+)\s*min", x) for x in datos if re.match(r"\d+\s*min", x)), None)
        # La calificación va primero («SP», «+13»); si el primer dato ya es la duración, no vino.
        cal = datos[0] if datos and not re.match(r"\d+\s*min", datos[0]) else None
        funciones, vistos = [], set()
        for attrs, hora in re.findall(r'<a class="hora"([^>]*)>\s*(\d{1,2}:\d{2})\s*</a>', b):
            f = re.search(r'data-formato="([^"]*)"', attrs)
            fmt, lang = _formato(f.group(1) if f else "")
            fila = (hora.zfill(5), fmt, lang)
            if fila not in vistos:
                vistos.add(fila)
                funciones.append({"h": fila[0], "fmt": fmt, "lang": lang})
        if funciones:
            out.append({"titulo": titulo,
                        "duracion": int(dur.group(1)) if dur else None,
                        "clasificacion": cal or None,
                        "sinopsis": None, "funciones": funciones})
    return out


def cartelera(url=URL, hoy=None):
    """Películas del día activo. Con `hoy` ('YYYY-MM-DD' o date), levanta ValueError si la
    página muestra otro día o no dice cuál: quien llama le asigna esa fecha a los horarios."""
    pagina = get(url)
    if hoy is not None:
        activo = dia_activo(pagina)
        if activo != str(hoy):
            raise ValueError(f"showcase: la página muestra el día {activo!r} y la corrida es del {hoy}")
    return parsear(pagina)
