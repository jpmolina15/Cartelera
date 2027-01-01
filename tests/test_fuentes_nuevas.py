"""SPEC-02: unica (semanal y diario), Multiplex, Showcase y su cruce en unify. Sin red.

Muestras reales guardadas en tests/fixtures/fuentes/ (las de Multiplex y Showcase, recortadas).
"""
import datetime
import pathlib
import json
import unittest
from unittest import mock

from carteleras import salas, unify
from carteleras.sources import cinemark, multiplex, showcase, unica

FIX = pathlib.Path(__file__).resolve().parent / "fixtures" / "fuentes"


def leer(nombre):
    return (FIX / nombre).read_text(encoding="utf-8", errors="replace")


def padron(sid):
    return {s["id"]: s for s in salas.cargar()}[sid]


class TestUnicaDiario(unittest.TestCase):
    def test_atlas_flores_dos_peliculas_con_idioma(self):
        r = unica.parsear_diario(leer("unica-atlas-flores_dia-idioma.html"))
        self.assertEqual([p["titulo"] for p in r["peliculas"]], ["¿QUERÉS SER MI HIJO?", "STREET FIGHTER"])
        self.assertEqual(r["peliculas"][0]["horarios"],
                         [{"h": "18:20", "lang": "D"}, {"h": "20:30", "lang": "D"}])
        self.assertEqual([x["h"] for x in r["peliculas"][1]["horarios"]], ["17:00", "19:30"])
        self.assertEqual(r["peliculas"][0]["duracion"], 95)
        self.assertEqual(r["peliculas"][0]["director"], "Hernán Guerschuny")

    def test_cinepolis_tres_horarios_en_dos_grupos(self):
        r = unica.parsear_diario(leer("unica-cinepolis-recoleta_dia-idioma.html"))
        ballena = r["peliculas"][0]
        self.assertEqual(ballena["titulo"], "LA CAÍDA DE LA BALLENA")
        self.assertEqual(ballena["horarios"], [{"h": "14:30", "lang": "S"}, {"h": "17:00", "lang": "S"},
                                               {"h": "19:30", "lang": "S"}])
        self.assertNotIn("Buscar", [p["titulo"] for p in r["peliculas"]])

    def test_linea_de_horarios_suelta(self):
        self.assertEqual(unica.parsear_horarios_dia("17 hs. (Subt.); 14.30 y 19.30 hs. (Subt.)"),
                         [{"h": "14:30", "lang": "S"}, {"h": "17:00", "lang": "S"}, {"h": "19:30", "lang": "S"}])
        self.assertEqual(unica.parsear_horarios_dia("12.20, 15 y 22.50 hs. (Cast.)")[2],
                         {"h": "22:50", "lang": "D"})
        self.assertEqual(unica.parsear_horarios_dia("21 hs."), [{"h": "21:00", "lang": ""}])

    def test_cerrado_hoy(self):
        html = ('<h5 class="card-title">PELI</h5><p class="card-text text-center"><b>17 hs. (Cast.)</b></p>'
                '<p>Atención (Martes y miércoles cerrado)</p>')
        r = unica.parsear_diario(html)
        self.assertEqual(r["cerrado"], {"martes", "miercoles"})
        martes, jueves = datetime.date(2026, 10, 27), datetime.date(2026, 10, 29)
        with mock.patch.object(unica, "get", return_value=html):
            self.assertTrue(unica.diario("u", martes)["cerrado_hoy"])
            self.assertFalse(unica.diario("u", jueves)["cerrado_hoy"])

    def test_cerrado_hoy_deja_la_sala_sin_datos_ese_dia(self):
        dias = ["2026-10-27", "2026-10-28"]
        datos = {"cerrado_hoy": True, "peliculas": [{"titulo": "PELI", "horarios": [{"h": "17:00", "lang": "D"}]}]}
        films = unify.construir([(padron("atlas-flores"), datos)], {}, dias, "2026-10-27")
        self.assertEqual(films, {})


class TestUnicaSemanal(unittest.TestCase):
    def setUp(self):
        self.r = unica.parsear_semanal(leer("unica-cosmos-uba_semanal.html"))

    def test_encabezado_y_rango(self):
        self.assertEqual(self.r["encabezado"], "SEMANA DEL JUEVES 22 AL MIÉRCOLES 28 DE OCTUBRE")
        self.assertEqual(unica.rango_semana(self.r["encabezado"], datetime.date(2026, 10, 26)),
                         (datetime.date(2026, 10, 22), datetime.date(2026, 10, 28)))
        self.assertEqual(len(self.r["peliculas"]), 7)

    def test_rango_cruza_mes_y_anio(self):
        e = "SEMANA DEL JUEVES 29 DE OCTUBRE AL MIÉRCOLES 4 DE NOVIEMBRE"
        self.assertEqual(unica.rango_semana(e, datetime.date(2026, 10, 30)),
                         (datetime.date(2026, 10, 29), datetime.date(2026, 11, 4)))
        e = "SEMANA DEL JUEVES 31 DE DICIEMBRE AL MIÉRCOLES 6 DE ENERO"
        self.assertEqual(unica.rango_semana(e, datetime.date(2026, 12, 28)),
                         (datetime.date(2026, 12, 31), datetime.date(2027, 1, 6)))
        self.assertIsNone(unica.rango_semana("SEMANA RARA", datetime.date(2026, 10, 26)))
        self.assertIsNone(unica.rango_semana(None, datetime.date(2026, 10, 26)))

    def _dias_con_horarios(self, datos, hoy, dias):
        films = unify.construir([(padron("cosmos-uba"), datos)], {}, dias, hoy)
        return sorted({d for f in films.values() for v in f["cines"].values() for d in v})

    def test_lunes_cruza_el_jueves_no_pasa_del_miercoles(self):
        # corrida un lunes (26/10), ventana lun..vie: jueves 29 y viernes 30 son otra semana.
        dias = ["2026-10-26", "2026-10-27", "2026-10-28", "2026-10-29", "2026-10-30"]
        con_encabezado = self._dias_con_horarios(self.r, "2026-10-26", dias)
        self.assertEqual(con_encabezado, ["2026-10-26", "2026-10-27", "2026-10-28"])
        # sin encabezado legible: hasta el miércoles siguiente a la corrida
        sin = dict(self.r, encabezado=None)
        self.assertEqual(self._dias_con_horarios(sin, "2026-10-26", dias), con_encabezado)
        # y con un encabezado ilegible, igual
        self.assertEqual(self._dias_con_horarios(dict(self.r, encabezado="SEMANA ???"), "2026-10-26", dias),
                         con_encabezado)

    def test_encabezado_viejo_no_repite_la_semana(self):
        # el jueves 29 la página todavía dice «22 al 28»: ningún horario después del miércoles
        dias = ["2026-10-29", "2026-10-30", "2026-10-31"]
        self.assertEqual(self._dias_con_horarios(self.r, "2026-10-29", dias), [])

    def test_sin_encabezado_corrida_en_miercoles(self):
        self.assertEqual(unica.semana_por_defecto(datetime.date(2026, 10, 28)),
                         (datetime.date(2026, 10, 28), datetime.date(2026, 10, 28)))
        self.assertEqual(unica.semana_por_defecto(datetime.date(2026, 10, 29))[1], datetime.date(2026, 11, 4))

    def test_gaumont_sigue_funcionando_como_alias(self):
        from carteleras.sources import gaumont
        self.assertIs(gaumont.expandir_semana, unica.expandir_semana)


class TestMultiplex(unittest.TestCase):
    """Muestras reales del 1/1/2027 (sitio rediseñado): home recortada + horarios de Belgrano del 2/1."""
    DIA = "2027-01-02"

    def setUp(self):
        self.home = multiplex.parsear_home(leer("multiplex-home-recorte.html"))
        self.cuerpo = leer("multiplex-horarios-182-2027-01-02.json")
        self.fs = multiplex.parsear_horarios(self.cuerpo, self.DIA, "182", self.home["titulos"])

    def test_complejo_por_etiqueta(self):
        self.assertEqual(self.home["complejos"]["Multiplex Belgrano"], "182")
        self.assertEqual(self.home["complejos"]["Multiplex Lavalle"], "184")
        self.assertNotIn("Multiplex Todos", self.home["complejos"])

    def test_titulo_hora_idioma_y_formato(self):
        self.assertEqual(len(self.fs), 43)                                   # todas las del JSON
        self.assertEqual(len({f["id"] for f in self.fs}), 43)
        self.assertTrue(all(f["dia"] == self.DIA and f["complejo"] == "182" for f in self.fs))
        av = [f for f in self.fs if f["titulo"] == "AVENGERS:DOOMSDAY"]
        # la hora es la de comienzo (13:30), no la «ajustada» de venta (14:00)
        self.assertEqual((av[0]["h"], av[0]["fmt"], av[0]["lang"]), ("13:30", "2D XTREMO", "S"))
        self.assertTrue(any(f["fmt"] == "4D + 3D INFINITY VISION" and f["lang"] == "D" for f in av))
        self.assertTrue(any(f["fmt"] == "" for f in self.fs))              # 2D común queda vacío
        self.assertEqual({f["lang"] for f in self.fs}, {"S", "D"})

    def _json(self, funciones, cod=205):
        return json.dumps({"allowSale": True, "peliculas": [{"codPelicula": cod, "grupos": [
            {"tecnologiaNombre": "2D", "idioma": "Subtitulada", "funciones": funciones}]}]})

    def test_trasnoche_queda_en_su_noche_y_mismo_dia_en_la_anterior(self):
        cuerpo = self._json([
            {"horaComienzoOriginal": "00:30", "mismoDia": True, "codFuncion": 1},    # madrugada del 2: noche del 1
            {"horaComienzoOriginal": "22:00", "mismoDia": False, "codFuncion": 2},
            {"horaComienzoOriginal": "0:15", "mismoDia": False, "codFuncion": 3}])   # madrugada del 3: noche del 2
        fs = multiplex.parsear_horarios(cuerpo, self.DIA, "182", self.home["titulos"])
        self.assertEqual([(f["dia"], f["h"]) for f in fs],
                         [("2027-01-01", "00:30"), ("2027-01-02", "22:00"), ("2027-01-02", "00:15")])

    def test_pelicula_sin_titulo_en_la_home_no_se_inventa(self):
        cuerpo = self._json([{"horaComienzoOriginal": "20:00", "mismoDia": False, "codFuncion": 9}], cod=99999)
        self.assertEqual(multiplex.parsear_horarios(cuerpo, self.DIA, "182", self.home["titulos"]), [])

    def test_respuesta_que_no_es_json_es_error(self):
        for cuerpo in ("", "<html>Just a moment...</html>", '{"otra": 1}'):
            with self.assertRaises(ValueError):
                multiplex.parsear_horarios(cuerpo, self.DIA, "182", {})

    def _get(self, pedidos, horarios=None):
        def get(url, **kw):
            pedidos.append(url)
            if "HorariosPorComplejo" not in url:
                return leer("multiplex-home-recorte.html")
            return self.cuerpo if horarios is None else horarios(url)
        return get

    def test_cartelera_un_pedido_por_dia_y_home_una_sola_vez(self):
        pedidos = []
        with mock.patch.object(multiplex, "get", self._get(pedidos)), mock.patch.dict(multiplex._MEMO, clear=True):
            belgrano = multiplex.cartelera("Multiplex Belgrano", "https://m.test/", ["2027-01-02", "2027-01-03"])
            lavalle = multiplex.cartelera("Multiplex Lavalle", "https://m.test/", ["2027-01-02"])
            with self.assertRaises(ValueError):
                multiplex.cartelera("Multiplex Marte", "https://m.test/", ["2027-01-02"])
        self.assertEqual(pedidos, ["https://m.test/",
                                   "https://m.test/Cartelera/HorariosPorComplejo?codComplejo=182&fecha=2027-01-02",
                                   "https://m.test/Cartelera/HorariosPorComplejo?codComplejo=182&fecha=2027-01-03",
                                   "https://m.test/Cartelera/HorariosPorComplejo?codComplejo=184&fecha=2027-01-02"])
        # la misma muestra respondió los dos días: las funciones repetidas (mismo id) no se duplican
        self.assertEqual(len(belgrano), 43)
        self.assertTrue(all(f["complejo"] == "182" for f in belgrano))
        self.assertTrue(lavalle and all(f["complejo"] == "184" for f in lavalle))

    def test_un_dia_caido_no_tira_la_sala_y_todos_caidos_es_error(self):
        un_dia = lambda url: self.cuerpo if url.endswith("2027-01-02") else ""
        with mock.patch.object(multiplex, "get", self._get([], un_dia)), mock.patch.dict(multiplex._MEMO, clear=True):
            self.assertEqual(len(multiplex.cartelera("Multiplex Belgrano", "https://m.test/", ["2027-01-02", "2027-01-03"])), 43)
        with mock.patch.object(multiplex, "get", self._get([], lambda url: "")), mock.patch.dict(multiplex._MEMO, clear=True):
            with self.assertRaises(ValueError):
                multiplex.cartelera("Multiplex Belgrano", "https://m.test/", ["2027-01-02", "2027-01-03"])

    def test_pagina_sin_complejos_es_error_no_vacio(self):
        with mock.patch.object(multiplex, "get", return_value="<html>Just a moment...</html>"), \
                mock.patch.dict(multiplex._MEMO, clear=True):
            with self.assertRaises(ValueError):
                multiplex.cartelera("Multiplex Belgrano", "https://m.test/", ["2027-01-02"])

    def test_unify_recorta_a_la_ventana_y_ordena_trasnoche_al_final(self):
        dias = ["2027-01-02", "2027-01-03"]
        trasnoche = dict(self.fs[0], h="00:05", id="x1")
        datos = self.fs + [trasnoche, dict(self.fs[0], dia="2027-02-20", id="x2")]
        films = unify.construir([(padron("multiplex-belgrano"), datos)], {}, dias, "2027-01-02")
        av = films["AVENGERS DOOMSDAY"]["cines"]["multiplex-belgrano"]
        self.assertEqual(list(av), ["2027-01-02"])                           # lo de febrero quedó afuera
        self.assertEqual(av["2027-01-02"][0]["h"], "13:00")
        self.assertEqual(av["2027-01-02"][-1]["h"], "00:05")
        self.assertNotIn("multiplex-lavalle", films["DUNA PARTE TRES"]["cines"])


class TestShowcase(unittest.TestCase):
    """Muestra real del 1/1/2027 a las 19 h (sitio rediseñado)."""
    def setUp(self):
        self.pagina = leer("showcase-belgrano-2027-01-01.html")
        self.r = showcase.parsear(self.pagina)

    def test_parseo(self):
        self.assertEqual(len(self.r), 7)
        self.assertEqual(sum(len(p["funciones"]) for p in self.r), self.pagina.count('class="hora"'))
        duna = next(p for p in self.r if p["titulo"] == "Duna: parte tres")
        self.assertEqual((duna["duracion"], duna["clasificacion"]), (150, "R-13"))
        self.assertEqual([(f["h"], f["fmt"], f["lang"]) for f in duna["funciones"]],
                         [("19:25", "", "S"), ("22:30", "", "S")])

    def test_formato_idioma_y_sala_especial_por_funcion(self):
        av = next(p for p in self.r if p["titulo"] == "Avengers: doomsday")
        self.assertEqual(sorted((f["h"], f["fmt"], f["lang"]) for f in av["funciones"]),
                         [("18:50", "", "S"), ("19:05", "", "D"), ("19:20", "2D INFINITY VISION", "S"),
                          ("21:25", "", "D"), ("21:40", "", "S"), ("22:20", "", "D"),
                          ("22:35", "2D INFINITY VISION", "S")])
        ju = next(p for p in self.r if p["titulo"].startswith("Jumanji"))
        self.assertIn({"h": "19:00", "fmt": "3D", "lang": "D"}, ju["funciones"])
        self.assertEqual({f["lang"] for p in self.r for f in p["funciones"]}, {"S", "D"})

    def test_formato_suelto(self):
        self.assertEqual(showcase._formato("2D · Subtitulada"), ("", "S"))
        self.assertEqual(showcase._formato("3D · Doblada"), ("3D", "D"))
        self.assertEqual(showcase._formato("4D · Castellano D-Box"), ("4D D-BOX", "D"))
        self.assertEqual(showcase._formato(""), ("", ""))

    def test_pagina_vieja_o_desafio_de_bots_da_vacio(self):
        self.assertEqual(showcase.parsear("<html>Just a moment...</html>"), [])

    def test_cartelera_exige_que_el_dia_activo_sea_el_de_la_corrida(self):
        import datetime
        self.assertEqual(showcase.dia_activo(self.pagina), "2027-01-01")
        with mock.patch.object(showcase, "get", return_value=self.pagina):
            self.assertEqual(len(showcase.cartelera("https://s.test/", datetime.date(2027, 1, 1))), 7)
            with self.assertRaises(ValueError):                              # no se cuelgan horarios de otro día
                showcase.cartelera("https://s.test/", datetime.date(2027, 1, 2))
        with mock.patch.object(showcase, "get", return_value=""):
            with self.assertRaises(ValueError):
                showcase.cartelera("https://s.test/", datetime.date(2027, 1, 1))

    def test_unify_solo_hoy(self):
        dias = ["2027-01-01", "2027-01-02", "2027-01-03"]
        films = unify.construir([(padron("showcase-belgrano"), self.r)], {}, dias, "2027-01-01")
        self.assertEqual(len(films), 7)
        for f in films.values():
            self.assertEqual(list(f["cines"]["showcase-belgrano"]), ["2027-01-01"])
        av = films["AVENGERS DOOMSDAY"]["cines"]["showcase-belgrano"]["2027-01-01"]
        self.assertEqual([r["h"] for r in av], ["18:50", "19:05", "19:20", "21:25", "21:40", "22:20", "22:35"])
        # si la fecha de la corrida no está en la ventana, no inventa un día
        self.assertEqual(unify.construir([(padron("showcase-belgrano"), self.r)], {}, dias, "2027-02-28"), {})


class TestUnicaDiarioEnUnify(unittest.TestCase):
    def test_solo_la_fecha_de_la_corrida(self):
        r = unica.parsear_diario(leer("unica-atlas-flores_dia-idioma.html"))
        dias = ["2026-10-27", "2026-10-28", "2026-10-29", "2026-10-30", "2026-10-31"]
        films = unify.construir([(padron("atlas-flores"), r)], {}, dias, "2026-10-27")
        self.assertEqual(len(films), 2)
        for f in films.values():
            self.assertEqual(list(f["cines"]["atlas-flores"]), ["2026-10-27"])
        sf = films["STREET FIGHTER"]["cines"]["atlas-flores"]["2026-10-27"]
        self.assertEqual(sf, [{"h": "17:00", "fmt": "", "lang": "D"}, {"h": "19:30", "fmt": "", "lang": "D"}])


class TestDespacho(unittest.TestCase):
    def test_fuente_desconocida_es_error_y_no_cae_en_gaumont(self):
        s = dict(padron("gaumont"), fuente="inventada")
        with self.assertRaises(ValueError):
            unify.construir([(s, [])], {}, ["2026-10-27"], "2026-10-27")
        with self.assertRaises(ValueError):
            unify.construir([(dict(padron("gaumont"), cfg={"url": "x", "modo": "raro"}), [])],
                            {}, ["2026-10-27"], "2026-10-27")


class TestSinopsisCinemark(unittest.TestCase):
    def test_descarta_precio_y_textos_cortos(self):
        self.assertIsNone(cinemark.sinopsis_valida("$28"))
        self.assertIsNone(cinemark.sinopsis_valida("$28 de entrada y mucho mas texto que pasa los cuarenta caracteres"))
        self.assertIsNone(cinemark.sinopsis_valida("Una de dibujos."))
        self.assertIsNone(cinemark.sinopsis_valida(None))
        largo = "Un desierto, otro planeta y una historia que sigue de donde la dejo la anterior."
        self.assertEqual(cinemark.sinopsis_valida(largo + "\\n"), largo)


if __name__ == "__main__":
    unittest.main()
