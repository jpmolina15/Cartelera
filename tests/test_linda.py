"""Linda (agenda del GCBA, SPEC-06): UTC -> Buenos Aires, funciones solo de fechasDelEvento, ciclo vs película,
desglose de componentes, sedes y corrida completa. Ninguno sale a la red (fixture real recortado)."""
import contextlib
import datetime
import io
import json
import pathlib
import tempfile
import unittest
from unittest import mock

import run
from carteleras import salas, unify
from carteleras.sources import linda
from tests import test_run_fuentes

FIX = pathlib.Path(__file__).resolve().parent / "fixtures" / "linda" / "linda-cine-recorte.json"
TZ = run.tz_ba()
DIAS = ["2026-10-28", "2026-10-29", "2026-10-30", "2026-10-31", "2026-11-01"]


def crudo():
    return json.loads(FIX.read_text(encoding="utf-8"))


def evento(titulo):
    return next(e for e in linda.eventos(crudo()["events"], TZ) if e["titulo"] == titulo)


def funciones(titulo):
    return [(f["dia"], f["h"]) for f in evento(titulo)["funciones"]]


class TestZonaHoraria(unittest.TestCase):
    def test_utc_a_buenos_aires(self):
        self.assertEqual(linda.a_ba("2026-11-01T02:59:00.000Z", TZ), ("2026-10-31", "23:59"))  # Cineclub Nocturna
        self.assertEqual(linda.a_ba("2026-11-02T00:00:00.000Z", TZ), ("2026-11-01", "21:00"))  # Lugones 21 h
        self.assertEqual(linda.a_ba("2026-11-01T03:30:00.000Z", TZ), ("2026-11-01", "00:30"))
        self.assertEqual(linda.a_ba("2026-10-28T18:00:00.000Z", TZ), ("2026-10-28", "15:00"))
        self.assertIsNone(linda.a_ba("basura", TZ))

    def test_nocturna_es_sabado_31_a_las_2359(self):
        self.assertEqual(funciones("Cineclub Nocturna en el Malba"), [("2026-10-31", "23:59")])

    def test_lugones_21h_del_dia_anterior(self):
        self.assertIn(("2026-11-01", "21:00"), funciones("Frank Borzage, un romántico en Hollywood – Parte 2"))
        self.assertNotIn(("2026-11-02", "00:00"), funciones("Frank Borzage, un romántico en Hollywood – Parte 2"))

    def test_ninguna_funcion_fuera_de_fechasDelEvento(self):
        crudos = {e["title"]: e for e in crudo()["events"]}
        for e in linda.eventos(crudo()["events"], TZ):
            esperadas = {linda.a_ba(i, TZ) for i in crudos[e["titulo"]]["fechasDelEvento"]}
            self.assertEqual({(f["dia"], f["h"]) for f in e["funciones"]}, esperadas, e["titulo"])


class TestParseo(unittest.TestCase):
    def test_solo_etiqueta_cine(self):
        crudos = crudo()["events"] + [{"title": "Teatro", "etiquetas": ["Teatro"], "fechasDelEvento": []}]
        self.assertEqual(len(linda.eventos_cine(crudos)), 19)
        self.assertEqual(len(linda.eventos(crudos, TZ)), 19)

    def test_desglose_borzage(self):
        e = evento("Frank Borzage, un romántico en Hollywood – Parte 2")
        por = {(f["dia"], f["h"]): f["p"] for f in e["funciones"]}
        p = por[("2026-10-28", "15:00")]
        self.assertEqual((p["titulo"], p["original"], p["anio"], p["director"]),
                         ("Fueros humanos", "Man’s Castle", "1933", "Frank Borzage"))
        self.assertIsNone(por[("2026-11-01", "21:00")])   # función del ciclo que el desglose no trae
        self.assertEqual(sum(1 for v in por.values() if v), 14)

    def test_desglose_sin_original_y_con_hora_en_el_summary(self):
        p = evento("Shohei Imamura bis")["funciones"]
        self.assertEqual([(f["h"], f["p"]["titulo"]) for f in p],
                         [("16:30", "El profundo deseo de los dioses"), ("20:30", "La balada de Narayama")])
        self.assertEqual(p[0]["p"]["original"], "Kamigami no fukaki yokubo")
        self.assertEqual(p[0]["p"]["anio"], "1968")
        h = evento("Las furias y Lo que le pasó a Reynoso")["funciones"]
        self.assertIsNone(h[0]["p"]["original"])   # «(Argentina, 1960)»: sin título original
        self.assertEqual(h[0]["p"]["anio"], "1960")

    def test_ciclo_sin_ficha_queda_ciclo(self):
        for t in ("Asterisco Festival Internacional de Cine LGBTIQ+", "Cineclub Nocturna en el Malba", "El tren fluvial"):
            e = evento(t)
            self.assertIsNone(e["unica"], t)
            self.assertTrue(all(f["p"] is None for f in e["funciones"]), t)

    def test_una_sola_ficha_es_pelicula(self):
        u = evento("El joven Frankenstein")["unica"]
        self.assertEqual((u["titulo"], u["director"], u["anio"]), ("El joven Frankenstein", "Mel Brooks", "1974"))
        # «Dirección: Av. Corrientes 1530» es un domicilio, no una ficha: sigue siendo una sola.
        self.assertEqual(evento("Museo de la subversión")["unica"]["director"], "Francisco D´Eufemia (CdC)")

    def test_prosa_con_fecha_no_inventa_peliculas(self):
        # En Frankenstein el texto dice «Sábado 31 de octubre a las 21 horas» y después «Dirección: Mel Brooks»
        # sin «(original; país; año)» antes: no es una ficha de desglose.
        self.assertEqual(linda.desglose(crudo()["events"][11]["componentes"]), [])

    def test_parser_tolerante(self):
        for basura in (None, [], [""], ["<details><summary>Viernes</summary>"], ["<p>Dirección:", "(;;)"], [5, None]):
            self.assertEqual(linda.desglose(basura), [])
            self.assertIsNone(linda.ficha_unica(basura) if basura and all(isinstance(x, str) for x in basura) else None)
        e = {"title": "Ciclo X", "slug": "ciclo-x", "etiquetas": ["Cine"], "ubicacion": {"titulo": "Malba"},
             "fechasDelEvento": ["2026-10-29T21:00:00.000Z"], "componentes": [None, 3, "<details><summary>x"]}
        p = linda.eventos([e], TZ)[0]
        self.assertEqual(p["funciones"], [{"dia": "2026-10-29", "h": "18:00", "p": None}])

    def test_entradas_repetidas_entre_eventos_se_descartan(self):
        self.assertIsNone(evento("Shohei Imamura bis")["entradas"])       # apunta a otro evento (observado)
        self.assertIsNone(evento("El joven Frankenstein")["entradas"])
        self.assertTrue(evento("Frank Borzage, un romántico en Hollywood – Parte 2")["entradas"].startswith("https://"))

    def test_url_del_evento(self):
        self.assertEqual(evento("Annemarie")["url"], "https://buenosaires.gob.ar/descubrir/annemarie")

    def test_evento_sin_funciones(self):
        e = {"title": "Sin fechas", "etiquetas": ["Cine"], "ubicacion": {"titulo": "Malba"}, "fechasDelEvento": [],
             "horarios": [{"dia": "jueves", "hora": "18:00"}], "componentes": []}
        p = linda.eventos([e], TZ)[0]
        self.assertEqual(p["funciones"], [])   # `horarios` no inventa funciones
        films = unify.construir([(_sala("malba-cine"), [p])], {}, DIAS, DIAS[0])
        self.assertEqual(films, {})


def _sala(id):
    return {s["id"]: s for s in salas.cargar()}[id]


class TestSedes(unittest.TestCase):
    def setUp(self):
        self.r = {"eventos": linda.eventos(crudo()["events"], TZ), "total": 19, "recibidos": 19, "cine": 19}

    def test_sedes_del_padron(self):
        cuenta = {}
        for s in salas.cargar():
            if s["fuente"] == "linda":
                cuenta[s["id"]] = len(linda.de_sede(self.r, s["cfg"]["sede"]))
        self.assertEqual(cuenta, {"sala-lugones": 9, "malba-cine": 5, "cc-recoleta": 3, "cc-25-de-mayo": 1})

    def test_ccr_con_barra_es_recoleta(self):
        self.assertTrue(linda.sede_es("CCR | Centro Cultural Recoleta", "Centro Cultural Recoleta"))
        self.assertFalse(linda.sede_es("Teatro Colón", "Centro Cultural Recoleta"))

    def test_sede_sin_sala_se_lista(self):
        sedes = [s["cfg"]["sede"] for s in salas.cargar() if s["fuente"] == "linda"]
        self.assertEqual(linda.sin_sala(self.r, sedes), {"Planetario Galileo Galilei": 1})


class TestUnify(unittest.TestCase):
    def construir(self, dias=DIAS):
        r = {"eventos": linda.eventos(crudo()["events"], TZ)}
        crudos = [(s, linda.de_sede(r, s["cfg"]["sede"])) for s in salas.cargar() if s["fuente"] == "linda"]
        return unify.construir(crudos, {}, dias, dias[0])

    def test_ciclo_con_clave_propia(self):
        films = self.construir()
        self.assertIn("linda:asterisco-festival-internacional-de-cine-lgbtiq", films)
        c = films["linda:asterisco-festival-internacional-de-cine-lgbtiq"]
        self.assertEqual(c["tipo"], "ciclo")
        self.assertEqual(set(c["cines"]), {"malba-cine"})
        self.assertEqual(c["url"], "https://buenosaires.gob.ar/descubrir/asterisco-festival-internacional-de-cine-lgbtiq")
        self.assertNotIn(unify.clave("Asterisco Festival Internacional de Cine LGBTIQ+"), films)
        self.assertTrue(all(f["tipo"] == "ciclo" for k, f in films.items() if k.startswith("linda:")))

    def test_ciclo_no_se_funde_con_una_comercial(self):
        # «Frida» (MALBA, una ficha) es película y se funde por clave con la comercial; un ciclo homónimo no.
        r = {"eventos": [dict(evento("Comedias de terror"), titulo="DUNE 3", slug="dune-3")]}
        films = unify.construir([(_sala("cc-recoleta"), r["eventos"])], {}, DIAS, DIAS[0])
        self.assertEqual(list(films), ["linda:dune-3"])

    def test_pelicula_directa(self):
        films = self.construir()
        f = films[unify.clave("El joven Frankenstein")]
        self.assertEqual((f["tipo"], f["director"], f["anio"]), ("pelicula", "Mel Brooks", "1974"))
        self.assertEqual(f["cines"], {"sala-lugones": {
            "2026-10-31": [{"h": "21:00", "fmt": "", "lang": ""}],
            "2026-11-01": [{"h": "18:00", "fmt": "", "lang": ""}]}})
        self.assertNotIn("ciclo", f)

    def test_desglose_a_peliculas_con_ciclo(self):
        films = self.construir()
        f = films[unify.clave("Fueros humanos")]
        self.assertEqual((f["tipo"], f["director"], f["anio"], f["original"]),
                         ("pelicula", "Frank Borzage", "1933", "Man’s Castle"))
        self.assertEqual(f["ciclo"], "Frank Borzage, un romántico en Hollywood – Parte 2")
        self.assertEqual(f["cines"]["sala-lugones"]["2026-10-28"],
                         [{"h": "15:00", "fmt": "", "lang": "", "ciclo": f["ciclo"]}])
        self.assertEqual(f["cines"]["sala-lugones"]["2026-10-31"][0]["h"], "18:00")
        # la función del 1/11 21:00 que el desglose no trae queda en el ciclo
        c = films["linda:frank-borzage-un-romantico-en-hollywood-parte-2"]
        self.assertEqual(c["tipo"], "ciclo")
        self.assertEqual(c["cines"]["sala-lugones"]["2026-11-01"], [{"h": "21:00", "fmt": "", "lang": ""}])

    def test_ventana_recorta(self):
        films = self.construir(["2026-10-30", "2026-10-31"])
        for f in films.values():
            for dias in f["cines"].values():
                self.assertTrue(set(dias) <= {"2026-10-30", "2026-10-31"})
        # Nocturna (31/10 23:59) entra por ser fecha de BA, no de UTC
        n = films["linda:cineclub-nocturna-en-el-malba"]
        self.assertEqual(n["cines"]["malba-cine"], {"2026-10-31": [{"h": "23:59", "fmt": "", "lang": ""}]})
        self.assertNotIn("linda:cineclub-nocturna-en-el-malba", self.construir(["2026-11-01"]))

    def test_sinopsis_corta(self):
        for f in self.construir().values():
            self.assertLessEqual(len(f["sinopsis"] or ""), 201)

    def test_funciones_ordenadas_por_hora(self):
        for f in self.construir().values():
            for dias in f["cines"].values():
                for rows in dias.values():
                    hs = [unify.horaComparable(r["h"]) for r in rows]
                    self.assertEqual(hs, sorted(hs))


class TestCorrida(unittest.TestCase):
    def setUp(self):
        linda.reiniciar()
        self.addCleanup(linda.reiniciar)

    def _correr(self, pedir, extra=None, sin_puntajes=True, token=""):
        t = test_run_fuentes.TestRunFuentes()
        fuentes = t._fuentes()
        fuentes["linda"] = lambda cfg, hoy: linda.de_sede(linda.todos(run.tz_ba()), cfg["sede"])
        tmp = pathlib.Path(tempfile.mkdtemp())
        out, err = io.StringIO(), io.StringIO()
        args = ["run.py", "--salida", str(tmp / "c.html"), "--json", str(tmp / "d.json")]
        if sin_puntajes:
            args.append("--sin-puntajes")
        d = test_run_fuentes._datos.crudos_4_salas()
        with mock.patch.object(run, "RELEVAR", fuentes), \
                mock.patch.object(run, "hoy_ba", return_value=datetime.date(2026, 10, 28)), \
                mock.patch.object(run.cinemark, "fichas", return_value=d["fichas"]), \
                mock.patch.object(linda, "pedir", pedir), mock.patch("sys.argv", args), \
                mock.patch.object(run.tmdb, "token_del_entorno", return_value=token), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            run.main()
        return json.loads((tmp / "d.json").read_text(encoding="utf-8")), out.getvalue(), err.getvalue()

    def test_corrida_completa_con_linda(self):
        c = crudo()
        pedidos = []
        ds, out, err = self._correr(lambda *a: pedidos.append(1) or (c["events"], 19))
        self.assertEqual(len(pedidos), 1)           # un solo pedido a Linda para las 4 salas
        self.assertNotIn("linda_incompleta", err)
        self.assertIn("linda_sin_sala=Planetario Galileo Galilei(1)", out)
        self.assertIn("recibidos=19/19", out)
        for sid in ("sala-lugones", "malba-cine", "cc-recoleta", "cc-25-de-mayo"):
            self.assertEqual(ds["salas"][sid]["fuente"], "linda")
            self.assertEqual(ds["salas"][sid]["cadena"], "autor")
        self.assertTrue(ds["salas"]["sala-lugones"]["con_datos"])
        ciclos = [k for k, f in ds["films"].items() if f["tipo"] == "ciclo"]
        self.assertIn("linda:frank-borzage-un-romantico-en-hollywood-parte-2", ciclos)
        self.assertIsNone(ds["films"][ciclos[0]]["tmdb_id"])

    def test_plantilla_trae_autor_atribucion_y_filtros(self):
        c = crudo()
        pedir = lambda *a: (c["events"], 19)
        t = test_run_fuentes.TestRunFuentes()
        fuentes = t._fuentes()
        fuentes["linda"] = lambda cfg, hoy: linda.de_sede(linda.todos(run.tz_ba()), cfg["sede"])
        tmp = pathlib.Path(tempfile.mkdtemp())
        d = test_run_fuentes._datos.crudos_4_salas()
        with mock.patch.object(run, "RELEVAR", fuentes), mock.patch.object(linda, "pedir", pedir), \
                mock.patch.object(run, "hoy_ba", return_value=datetime.date(2026, 10, 28)), \
                mock.patch.object(run.cinemark, "fichas", return_value=d["fichas"]), \
                mock.patch("sys.argv", ["run.py", "--diseno", "anterior", "--sin-puntajes", "--salida", str(tmp / "c.html"),
                                        "--json", str(tmp / "d.json")]), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            run.main()
        html = (tmp / "c.html").read_text(encoding="utf-8")
        for texto in ("c-autor", "atribucion-linda", "CC BY 2.5 AR", 'id="f-tipo"', 'id="f-autor"',
                      "Ciclos y festivales", "Solo salas de autor"):
            self.assertIn(texto, html)

    def test_los_ciclos_no_van_a_tmdb(self):
        c = crudo()
        vistos = []

        def falso(films, cache, token, *a, **k):
            vistos.extend(films)
            return {}, {"invalido": False, "con_id": 0, "total": len(films), "verificadas": 0, "cache": 0,
                        "sin_score_votos": 0, "pedidos": 0, "sin_match": [], "sin_match_claves": [], "nuevas": 0}
        with mock.patch.object(run.tmdb, "resolver", falso), mock.patch.object(run.rt, "puntaje", return_value=None):
            ds, out, err = self._correr(lambda *a: (c["events"], 19), sin_puntajes=False, token="x")
        self.assertTrue(vistos)
        self.assertFalse([k for k in vistos if k.startswith("linda:")])
        self.assertIn(unify.clave("Fueros humanos"), vistos)   # las películas del desglose sí

    def test_linda_incompleta_avisa(self):
        ds, out, err = self._correr(lambda *a: (crudo()["events"], 283))
        self.assertIn("ATENCION linda_incompleta", err)

    def test_linda_caida_no_frena(self):
        ds, out, err = self._correr(lambda *a: ([], None))
        self.assertIn("ATENCION linda_incompleta", err)
        for sid in ("sala-lugones", "malba-cine", "cc-recoleta", "cc-25-de-mayo"):
            self.assertIn(sid, ds["sin_datos"])
        self.assertTrue(ds["salas"]["showcase-belgrano"]["con_datos"])


class TestPedido(unittest.TestCase):
    def test_pedir_tolera_basura(self):
        for cuerpo in ("", "no es json", "[]", '{"events": 3}'):
            with mock.patch.object(linda.http, "get", return_value=cuerpo):
                self.assertEqual(linda.pedir(), ([], None))
        with mock.patch.object(linda.http, "get", return_value='{"events":[{"a":1}],"pagination":{"total":7}}'):
            self.assertEqual(linda.pedir(), ([{"a": 1}], 7))


if __name__ == "__main__":
    unittest.main()
