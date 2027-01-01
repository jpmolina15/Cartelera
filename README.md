# Carteleras

Releva la cartelera semanal de las salas de CABA del padrón `data/salas.json` y
publica una web con tres vistas: **Películas**, **Por cine** y **Calendario**.

Salas hoy (21; las 4 últimas son de autor, vía Linda): Cinemark Caballito, Hoyts Abasto, Hoyts DOT, Cinemark Palermo, Cinemark Puerto Madero,
Cinemark Parque Brown, Atlas Caballito, Cine Gaumont (Espacio INCAA Km 0), Multiplex Belgrano, Multiplex Lavalle,
Showcase Belgrano, Cine Cosmos UBA, Atlas Flores, Atlas Liniers, Atlas Alcorta, Atlas Patio Bullrich,
Cinépolis Recoleta, Sala Lugones, MALBA Cine, Centro Cultural Recoleta y CC 25 de Mayo. Cada sala tiene id, barrio, comuna, coordenadas, cadena
(define el color), `fuente` (módulo de `carteleras/sources/`), `cfg` (parámetros
para ese módulo), `alcance` (`semana`: la fuente publica varios días; `dia`: solo el día de la corrida) y
`cobertura` (`completa` o `parcial`: la fuente lista solo parte de la cartelera). `activa: false` saca una sala de la
corrida sin borrarla. `carteleras/salas.py` valida el padrón (incluye `alcance` y `cobertura`) y `run.py` aborta si es
inválido. Para agregar una sala de una fuente existente alcanza con una entrada nueva en el JSON.

Sólo biblioteca estándar de Python 3. Sin dependencias. Una credencial opcional: `TMDB_TOKEN` (ver «TMDb por API»).

```bash
python3 run.py                      # releva todo y genera salida/cartelera.html + salida/datos.json
python3 run.py --salida salida/cartelera-caba.html --json salida/datos-caba.json   # para probar sin pisar lo de la rutina
python3 run.py --sin-puntajes       # más rápido, sin consultar TMDb
python3 -m unittest discover -s tests -t .
node --test tests/js/*.test.js     # funciones puras de filtros (bloque al principio de templates/app.js)
node scripts/contar_watchlist.mjs <export.zip|watchlist.csv> salida/datos-caba.json   # conteo local de matches de una watchlist (no imprime títulos que no cruzan)
```

**Ventana y fechas.** La ventana es la fecha de Buenos Aires de la corrida + 4 días (no depende de Cinemark). Las fuentes «solo hoy»
(unica diario, Showcase) se asignan siempre a esa fecha; los días siguientes de esas salas se muestran con la leyenda «Esta sala publica
su programación día a día» (nunca se copian horarios a otros días). El dataset trae por sala `alcance`, `cobertura` y `dias_con_datos`.
La rutina diaria tiene que correr a las 11:00 ART (no antes de las 10).

Tests (ninguno sale a la red): `test_fuentes_nuevas.py` (unica semanal/diario, Multiplex, Showcase y su cruce, con muestras reales en `tests/fixtures/fuentes/`), `test_run_fuentes.py` (corrida completa con fuentes falsas), `test_tmdb.py` (matching, caché, 401/429, corrida completa y anti-fuga del token, con respuestas guardadas en `tests/fixtures/tmdb/`), `test_parsers.py` (parsers frágiles),
`test_salas.py` (padrón), `test_unify_salas.py` (cruce por sala y no regresión
contra `tests/legacy_unify.py`, el `construir` de `main` con 4 salas fijas),
`test_cinemark_fixture.py` (JSON-LD real recortado en `tests/fixtures/`).

`run.py` imprime un resumen al final (películas por sala, cuántas con puntaje,
pedidos HTTP y duración) y escribe en stderr `ATENCION sin_datos=<ids de sala>`
si alguna quedó en cero, o `ATENCION sin_puntajes=<tmdb|rt>` si un proveedor de
puntajes no devolvió ninguno.

## Pantalla nueva (diseño jpelis)

Es la que sale por defecto desde el 1/1/2027 (`python3 run.py --publicar public`). Para volver a la de antes: `--diseno anterior`.
Para rehacerla sin relevar: `python3 -m carteleras.vista salida/datos.json salida/jpelis.html`.

- `carteleras/vista.py` arma los datos (títulos legibles, temas, parecidas con su motivo) y `templates/jpelis.html` los muestra.
- `data/notas.json`: lo escrito a mano por película (críticas, género, Letterboxd, IMDb, plataforma, afiche dibujado). Es opcional: sin
  notas la ficha se arma sola. Los puntajes nunca van ahí, porque cambian.
- Afiches: 15 dibujados a mano; el resto se dibuja solo según el tema y el título. No se usan afiches oficiales.
- Las funciones de hoy que ya empezaron y los días pasados no se muestran. Letterboxd va como enlace, sin número: no deja leer sus puntajes.
- Con `TMDB_TOKEN` se suman puntaje de TMDB, géneros, plataformas en la Argentina y el filtro «Mis guardadas» de Letterboxd.

## De dónde sale cada dato

| Sala | Fuente | Cómo |
|---|---|---|
| Cinemark y Hoyts (6 salas) | `cinemark.com.ar` | JSON-LD renderizado del lado del servidor en `/cartelera/<slug>` (una página por sala, en serie); la ficha en el payload de Next.js de `/pelicula/<slug>` (máx. 4 en paralelo). La sinopsis se descarta si tiene menos de 40 caracteres o empieza con `$` (a veces el payload trae un precio) |
| Atlas Caballito | `atlascines.com` | API interna sin auth (`GetFechasDisponibles`, `GetCacheFuncionesComplejoPeliculaFecha`), complejo 191 (`cfg.complejo`). Si la API viene vacía (503 de Cloudflare) cae a unica diario: la sala pasa a `dia`/`parcial` en esa corrida (`cfg.respaldo` en el padrón) |
| Gaumont y Cosmos UBA | `www.unica-cartelera.com.ar` | Programación semanal en prosa (`unica.semanal`, `expandir_semana`). Se reparte solo dentro de la semana del encabezado «SEMANA DEL JUEVES dd AL MIÉRCOLES dd DE <mes>»; sin encabezado legible, hasta el miércoles siguiente a la fecha de corrida |
| Atlas Flores, Liniers, Alcorta, Patio Bullrich y Cinépolis Recoleta | `www.unica-cartelera.com.ar` | Una tarjeta por película con los horarios **del día de la consulta** e idioma (Cast. = D, Subt. = S) (`unica.diario`). Cobertura **parcial** (observado: lista 2 películas donde la web oficial de Cinépolis lista más de 25). «(Martes y miércoles cerrado)»: si la corrida cae en ese día, la sala queda sin datos |
| Multiplex Belgrano y Lavalle | `multiplex.com.ar` | Sitio rediseñado (observado el 1/1/2027): la home ya no trae la programación. Un pedido a la home (compartido) da el código de cada complejo (`v2-ctab data-cod`) y el título de cada película (`v2-mcard data-cod` + `alt` del afiche); después un pedido por complejo y día de la ventana a `/Cartelera/HorariosPorComplejo?codComplejo=&fecha=` (JSON de ~8 KB, espaciados 1 s; 11 pedidos por corrida). Hora = `horaComienzoOriginal`; la respuesta es la noche de cine de esa fecha (`mismoDia` = madrugada, va a la noche anterior); deduplicado por `codFuncion`. Su robots.txt bloquea `/api/`, no esta ruta |
| Showcase Belgrano | `todoshowcase.com/cartelera/belgrano` | HTML del lado del servidor (rediseñado, observado el 1/1/2027): `<ul class="cartelera-dia">`, formato, idioma y sala especial por función en `data-formato`. Solo el día activo, que tiene que ser el de la corrida (si no, error y la sala queda sin datos). La página solo lista los horarios que todavía no pasaron (observado a las 19 h). Ya no trae sinopsis |
| Sala Lugones, MALBA Cine, CC Recoleta, CC 25 de Mayo (`cadena: autor`) | `linda.buenosaires.gob.ar` (agenda cultural del GCBA, CC BY 2.5 AR) | **Un solo pedido por corrida** (`/api/frontend/events/filter`, ~1 MB, se verifica `len(events) == total`; si no, `ATENCION linda_incompleta`). Eventos con etiqueta `Cine`; función = cada elemento de `fechasDelEvento` (UTC -> hora de Buenos Aires; `horarios` no se usa). Linda nombra el ciclo, no la película: cada evento es un **ciclo** (`tipo: "ciclo"`, clave `linda:<slug>`, sin TMDb ni watchlist). Si `componentes` trae el desglose por película (`<details>` con fecha, hora, título, `(original; país; año)` y `Dirección:`) y coincide con una función, esa función es de la **película** (con TMDb y cruce con la watchlist) marcada «Ciclo: …»; con una única ficha el evento es película directa. «Entradas» se omite si el mismo enlace lo repiten varios eventos (error observado). Sedes: «Teatro San Martín», «Malba», «Centro Cultural Recoleta», «Centro Cultural 25 de Mayo»; las demás (Planetario) se descartan y se listan en `linda_sin_sala=`. MALBA directo **no** se scrapea (su robots.txt bloquea bots de IA) |
| TMDb (id, títulos, puntaje) | `api.themoviedb.org` | API oficial v3 con `TMDB_TOKEN`: 1 búsqueda + 1 ficha por película nueva, **verificando el director**. Caché en `data/tmdb-cache.json` |
| Puntajes | `rottentomatoes.com` | Tomatómetro y público; requiere headers de navegador completos |

## TMDb por API (`carteleras/tmdb.py`)

Da por película: `tmdb_id`, `titulo_original`, `titulo_local` (es-AR, si falta es-MX, es-ES),
`titulo_en`, `anio_tmdb` y el puntaje (`score`, sólo con `vote_count >= 20`). Con `tmdb_id` la
tarjeta muestra «Ver en Letterboxd» (`letterboxd.com/tmdb/<id>/`) y «TMDb»; sin id no hay enlaces.

- **Credencial:** API Read Access Token (v4) en la variable `TMDB_TOKEN`; viaja en el header
  `Authorization: Bearer`, nunca en URLs. No se imprime ni se guarda en el HTML, el JSON, la caché ni el log.
- **Sin token** la corrida sigue como antes (sin TMDb; Rotten Tomatoes igual) y avisa por stderr
  `ATENCION sin_clave=tmdb`. Con token inválido (401): `ATENCION clave_invalida=tmdb`. 429: espera `Retry-After`, máx. 2 reintentos.
- **Matching:** el título del cine (u original) tiene que ser igual, normalizado, al título es-AR u original de TMDb
  (no hay match por subcadena). Con director en el cine, tiene que coincidir. Sin director: título exacto y
  año ±1, o único candidato exacto (reestrenos). Eventos (Recital/Musical, WORLD TOUR, LIVE, CONCERT): sólo título exacto.
  Sin match es mejor que match equivocado.
- **Caché** `data/tmdb-cache.json` (se commitea; sin puntajes ni credenciales). Se invalida si cambian el director o el año
  del cine. Para corregir un match equivocado, editar la entrada a mano: poner el `tmdb_id` correcto y `"verif": "manual"`;
  la corrida la respeta siempre.
- **Resumen:** `tmdb=<con puntaje> tmdb_id=<n>/<total> verificadas=<n> cache=<hits> sin_score_votos=<n> pedidos_tmdb=<n>`
  y la lista `sin_tmdb_id=...` para revisar a mano.
- **Prueba real en tu terminal:** `export TMDB_TOKEN='...'` y `scripts/probar_tmdb.sh` (o sin exportar: lo pide sin mostrarlo).
  Corre `run.py`, informa el porcentaje con id, las que quedaron sin match y 5 enlaces de Letterboxd para abrir, y hace el
  grep anti-fuga del token en el HTML, el JSON, la caché y el log. Nunca pegar el token en el chat.
- **Rutina:** `TMDB_TOKEN` va como variable del entorno remoto. El prompt debe prohibir `env`, `printenv`, `set -x`
  y cualquier `echo` de variables `TMDB_*`.
- **Atribución:** el pie dice «Datos de películas: TMDB. This product uses the TMDB API but is not endorsed or certified by TMDB.»
  cuando hay datos de TMDb. Falta incorporar el logo oficial (hoy es un enlace de texto).

## Catálogo «En casa» (`carteleras/catalogo.py`)

Vista «Veo en casa» de la pantalla jpelis: películas que no dependen de la cartelera y en qué plataforma por
suscripción están en la Argentina (datos de JustWatch vía TMDb). Primera versión: la semilla es una watchlist
exportada de Letterboxd.

- **Semilla:** `data/watchlist.csv` (el `watchlist.csv` del export de Letterboxd: Date, Name, Year, Letterboxd URI).
  Si el archivo no está, no hay catálogo y la pantalla sale como siempre. Otra ruta: `--catalogo RUTA`.
- **Búsqueda:** por título y año con las reglas de la cartelera (título igual y año ±1). Si no aparece, un segundo
  intento con los títulos en inglés y el año de estreno. Las series no se encuentran (solo se buscan películas).
- **Caché** `data/catalogo-cache.json` (`--cache-catalogo`): película nueva = 1 búsqueda + 1 ficha, una sola vez.
  Cada corrida vuelve a pedir la ficha de hasta 60 entradas con más de 7 días (las plataformas cambian); lo no
  encontrado se reintenta a los 30 días. Sin `TMDB_TOKEN` se usa lo que haya en la caché. Para que la rutina no
  repita pedidos, la caché se tiene que commitear junto con `public/index.html`.
- **En la pantalla:** las del catálogo que también están en cartel conservan su ficha; las demás entran sin
  horarios (`ca: 2`) y solo aparecen en «Veo en casa», con filtro por plataforma.
- **Afiches:** por defecto, los ilustrados. Con `--afiches-tmdb` el catálogo muestra los de TMDb desde
  `image.tmdb.org` (los carga el navegador; si uno falla queda el ilustrado). No se copian al repo.
- **Resumen:** `catalogo=<con id>/<total> con_plataforma=<n> nuevas=<n> refrescadas=<n> pendientes=<n> sin_match=<n> pedidos_catalogo=<n>`.
- **Prueba sin relevar salas:** `scripts/probar_catalogo.sh [--afiches] watchlist.csv datos.json` (token como en
  `probar_tmdb.sh`; deja todo en `salida/`, que no se commitea).

## Dominios que el entorno tiene que permitir

```
*.cinemark.com.ar
*.atlascines.com
*.multiplex.com.ar
*.todoshowcase.com
linda.buenosaires.gob.ar      <- agenda cultural del GCBA (SPEC-06; un pedido por corrida)
*.unica-cartelera.com.ar     <- con www; el dominio pelado devuelve 403
*.themoviedb.org              <- hoy alcanza con api.themoviedb.org (themoviedb.org web da 403)
api.themoviedb.org
*.rottentomatoes.com
*.frame.claudeusercontent.com <- para releer el artifact antes de republicarlo
```

**IMDb y Letterboxd no se pueden usar aunque el dominio esté permitido.** No es
un problema de lista blanca sino de los sitios: `imdb.com` responde 202 con un
cuerpo de ~2 KB (desafío de bots) y `letterboxd.com` responde 403. Habría que
usar una API con clave, y hoy el proyecto no usa ninguna. Las películas
argentinas del Gaumont además casi no figuran en Rotten Tomatoes, así que para
ésas TMDb era la única fuente.

**Desde la corrida del 06/10/2026 el scraping de themoviedb.org cayó en la misma bolsa (reemplazado por la API, ver arriba).**
`themoviedb.org` empezó a responder 403 con el interstitial de Cloudflare
("Just a moment..."), tanto en la búsqueda como en la ficha, y no alcanza con
mandar headers completos de navegador como en Rotten Tomatoes: se probó y
sigue dando 403. `api.themoviedb.org` responde 401 porque pide clave. Mientras
dure, la web sale sólo con los puntajes de Rotten Tomatoes y las películas
argentinas del Gaumont quedan sin ninguno. Se salió con la API oficial.

**WebFetch está bloqueado aunque el tráfico directo pase.** Por eso todo el
código usa `urllib` y no WebFetch.

## Cosas que se rompen y cómo se arreglan

**Una película aparece duplicada.** Cada cine la nombra distinto y la
normalización no alcanzó. Agregar una entrada a `ALIAS` en
`carteleras/unify.py`. Ya están cargados los dos casos conocidos: *Harry
Potter 25° Aniversario* y *La noche del demonio 6*.

**Una sala aparece en cero.** Casi nunca es que no haya funciones: o cambió la
estructura del sitio, o el dominio se cayó de la lista blanca. `run.py` lo
avisa por stderr.

**Un proveedor de puntajes queda en cero.** Mismo síntoma y misma causa: el
sitio cambió o empezó a servir un desafío de bots. `run.py` avisa con
`ATENCION sin_puntajes=<proveedor>`. Conviene verificarlo a mano antes de tocar
los parsers: si `urllib` ya recibe un 403 o un cuerpo de "Just a moment...",
el problema no está en las expresiones regulares.

**Los horarios del Gaumont o Cosmos salen mal.** Es la fuente más frágil porque viene en
prosa. Los tests de `tests/test_parsers.py` cubren los tres casos que ya
fallaron una vez; agregar el nuevo caso ahí antes de tocar el parser.

**Otras rarezas conocidas, ya contempladas:**

- Cinemark emite `startDate` con zona horaria malformada (`...Z-03:00`). La `Z`
  es un bug del sitio: la hora de pared ya es local de Buenos Aires.
- Atlas trunca los títulos a 30 caracteres en el listado.
- Cinemark pega palabras en las sinopsis (`un librosobre`); Atlas se come el
  espacio tras las comas. Se prefiere el texto de Atlas y se corrige sólo lo
  que se puede corregir sin adivinar.
- Cinemark y Hoyts **no informan idioma por función**, sólo los idiomas
  disponibles por película: la letra D/S sólo se muestra si hay uno solo.
- La ventana de días la define lo que publica Cinemark, no es una elección.

## Prompt de la rutina

```
Actualizar la cartelera semanal de cuatro cines de Buenos Aires.

1. Ejecutar en el repo clonado:
       python3 run.py
   Usa urllib, NO WebFetch (WebFetch está bloqueado en este entorno).
   Leer el resumen que imprime al final.

2. Si el resumen trae "ATENCION sin_datos=<sala>", NO abortar: publicar
   igual con las salas que sí se relevaron y decir cuáles faltaron y por qué.
   Nunca inventar horarios ni reutilizar los de la semana pasada.

3. Publicar salida/cartelera.html en el artifact YA EXISTENTE, sin crear
   uno nuevo:
   - primero leerlo con action "read" y esta url:
     https://claude.ai/code/artifact/48264826-0395-45e1-a12b-3c4d86dd2d8d
   - después republicar sobre esa MISMA url pasándola como `url`.

4. Avisar con PushNotification dentro de <routine_summary>. Primera oración:
   cuántas películas hay y si hubo estrenos. Después: el link a la página,
   los títulos mejor puntuados y cualquier sala que haya quedado sin datos.
```

El paso 3 no es opcional: si se publica sin pasar `url`, se crea una página
nueva con otra dirección y el link anclado queda congelado en la versión vieja.

## Watchlist de Letterboxd (SPEC-05)

«Conectar Letterboxd» lee en el navegador el `.zip` del export (solo `watchlist.csv`, por partes con `Blob.slice`; nunca `profile.csv`) o el CSV suelto,
y marca las películas en cartel cuyo `tmdb_id` coincide por título + año TMDb (±1). Sin red, sin logs; «Recordar» guarda solo `tmdb_id` en
`cartelera-caba-watchlist-v1`. Lógica pura en el bloque `WL` de `templates/app.js`; tests en `tests/js/watchlist.test.js` con zips/CSV sintéticos.
