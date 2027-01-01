#!/usr/bin/env bash
# Prueba real del catálogo «En casa» sin relevar las salas. El token no se escribe en ningún archivo.
#
#   scripts/probar_catalogo.sh [--afiches] [watchlist.csv] [datos.json]
#
# Token: igual que scripts/probar_tmdb.sh (TMDB_TOKEN exportado o Llavero `cartelera-tmdb`).
# Hace: busca en TMDb las películas de la watchlist (caché en salida/catalogo-cache.json, que no se
# commitea), y arma salida/jpelis-en-casa.html con la cartelera de `datos.json` más el catálogo.
# --afiches: usa los afiches de TMDb en el catálogo. No usa `env`, `printenv`, `set -x` ni imprime la variable.
set -u
cd "$(dirname "$0")/.."

AFICHES=0
[ "${1:-}" = "--afiches" ] && { AFICHES=1; shift; }
CSV="${1:-data/watchlist.csv}"; DATOS="${2:-salida/datos.json}"
CACHE=salida/catalogo-cache.json; HTML=salida/jpelis-en-casa.html; LOG=salida/prueba-catalogo.log
[ -f "$CSV" ] || { echo "No está $CSV (el watchlist.csv exportado de Letterboxd)." >&2; exit 2; }
[ -f "$DATOS" ] || { echo "No está $DATOS (lo genera run.py)." >&2; exit 2; }

if [ -z "${TMDB_TOKEN:-}" ]; then
  TMDB_TOKEN=$(security find-generic-password -s cartelera-tmdb -w 2>/dev/null) || TMDB_TOKEN=""
fi
[ -n "${TMDB_TOKEN:-}" ] || { echo "No hay token de TMDb: ver scripts/probar_tmdb.sh." >&2; exit 2; }
export TMDB_TOKEN

python3 - "$CSV" "$DATOS" "$CACHE" "$HTML" "$AFICHES" >"$LOG" 2>&1 <<'PY'
import collections, json, pathlib, sys
sys.path.insert(0, ".")
from carteleras import catalogo, tmdb, vista
csv_, datos, cache, html, afiches = sys.argv[1:6]
lista, st = catalogo.armar(csv_, cache, tmdb.token_del_entorno())
if st is None:
    sys.exit("el archivo no tiene películas")
if st["invalido"]:
    print("ATENCION clave_invalida=tmdb")
print(f"catalogo={st['con_id']}/{st['total']} con_plataforma={st['con_plataforma']} nuevas={st['nuevas']} "
      f"refrescadas={st['refrescadas']} pendientes={st['pendientes']} sin_match={len(st['sin_match'])} pedidos_catalogo={st['pedidos']}")
n = collections.Counter(p["nombre"] for e in lista for p in e["plataformas"])
print("plataformas: " + ", ".join(f"{k} {v}" for k, v in n.most_common(12)))
print("sin_match: " + " | ".join(st["sin_match"]))
d = json.loads(pathlib.Path(datos).read_text(encoding="utf-8"))
d["catalogo"], d["afiches_tmdb"] = lista, afiches == "1"
pathlib.Path(html).write_text(vista.pagina(d), encoding="utf-8")
print(f"{html} {pathlib.Path(html).stat().st_size} bytes")
PY
RC=$?
cat "$LOG"
echo; echo "Anti-fuga (tiene que decir 0 en los tres):"
FALLA=0
for a in "$HTML" "$CACHE" "$LOG"; do
  if [ -f "$a" ]; then n=$(grep -c -F -f <(printf '%s\n' "$TMDB_TOKEN") "$a" 2>/dev/null); n=${n:-0}; else n=0; fi
  echo "  $a: $n"
  [ "$n" -eq 0 ] || FALLA=1
done
[ $FALLA -eq 0 ] && echo "OK: el token no aparece." || echo "FUGA: el token aparece. No commitear ni publicar."
[ $RC -eq 0 ] || exit $RC
exit $FALLA
