"""Catálogo «En casa»: lectura del export de Letterboxd, búsqueda en TMDb con caché y ritmo bajo, y su lugar en la pantalla. Sin red."""
import json
import pathlib
import tempfile
import unittest

from carteleras import catalogo, vista

CSV = ("Date,Name,Year,Letterboxd URI\n"
       "2018-10-28,Moonlight,2016,https://boxd.it/d6bE\n"
       "2018-10-28,\"Paris, Texas\",1984,https://boxd.it/29Pq\n"
       "2019-01-02,Moonlight,2016,https://boxd.it/d6bE\n"          # repetida
       "2020-05-05,Peli Que No Existe,2020,https://boxd.it/zzzz\n"
       "2021-01-01,Homonima,1999,https://boxd.it/hhhh\n"
       ",,,\n")
FICHAS = {
    "376867": {"id": 376867, "title": "Moonlight", "original_title": "Moonlight", "release_date": "2016-10-21", "runtime": 111,
               "vote_average": 7.4, "vote_count": 7000, "imdb_id": "tt4975722", "poster_path": "/moon.jpg",
               "genres": [{"id": 18, "name": "Drama"}], "credits": {"crew": [{"job": "Director", "name": "Barry Jenkins"}]},
               "translations": {"translations": [{"iso_639_1": "es", "iso_3166_1": "AR", "data": {"title": "Luz de luna"}}]},
               "watch/providers": {"results": {"AR": {"link": "https://www.themoviedb.org/movie/376867/watch?locale=AR",
                                                      "flatrate": [{"provider_name": "Netflix"}, {"provider_name": "MUBI"}],
                                                      "rent": [{"provider_name": "Apple TV"}]}}}},
    "655": {"id": 655, "title": "Paris, Texas", "original_title": "Paris, Texas", "release_date": "1984-09-19", "runtime": 145,
            "vote_average": 8.1, "vote_count": 2000, "poster_path": "/../malo", "genres": [{"id": 18}],
            "credits": {"crew": [{"job": "Director", "name": "Wim Wenders"}]}},
    "77": {"id": 77, "title": "Homonima", "original_title": "Homonima", "release_date": "2010-01-01"},
}
BUSQUEDAS = {"Moonlight": [{"id": 376867, "title": "Luz de luna", "original_title": "Moonlight", "release_date": "2016-10-21"}],
             "Paris, Texas": [{"id": 655, "title": "Paris, Texas", "original_title": "Paris, Texas", "release_date": "1984-09-19"}],
             "Homonima": [{"id": 77, "title": "Homonima", "original_title": "Homonima", "release_date": "2010-01-01"}]}


EN_INGLES = {("Fallen Leaves", "2023"): [{"id": 986, "title": "Fallen Leaves", "original_title": "Kuolleet lehdet", "release_date": "2023-09-15"}]}
FICHAS["986"] = {"id": 986, "title": "Fallen Leaves", "original_title": "Kuolleet lehdet", "release_date": "2023-09-15"}


def api(log):
    def pedir(ruta, params):
        log.append(ruta)
        if ruta == "/search/movie":
            if params["language"] == "en-US":          # segundo intento: títulos en inglés, con el año
                return 200, {"results": EN_INGLES.get((params["query"], params["primary_release_year"]), [])}
            return 200, {"results": BUSQUEDAS.get(params["query"], [])}
        d = FICHAS.get(ruta.rsplit("/", 1)[1])
        return (200, d) if d else (404, None)
    return pedir


class Catalogo(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.csv = self.tmp / "watchlist.csv"
        self.csv.write_text(CSV, encoding="utf-8")
        self.cache = self.tmp / "cache.json"

    def test_lee_el_export_sin_repetidos(self):
        filas = catalogo.leer_csv(self.csv)
        self.assertEqual([(f["titulo"], f["anio"]) for f in filas],
                         [("Moonlight", "2016"), ("Paris, Texas", "1984"), ("Peli Que No Existe", "2020"), ("Homonima", "1999")])
        self.assertEqual(catalogo.leer_csv(self.tmp / "no-esta.csv"), [])

    def test_sin_archivo_no_hay_catalogo_ni_pedidos(self):
        log = []
        self.assertEqual(catalogo.armar(self.tmp / "no-esta.csv", self.cache, "tok", pedir=api(log)), ([], None))
        self.assertEqual(log, [])

    def test_busca_guarda_y_no_inventa(self):
        log = []
        lista, st = catalogo.armar(self.csv, self.cache, "tok", pedir=api(log), hoy="2027-01-01")
        self.assertEqual([e["tmdb_id"] for e in lista], ["376867", "655"])
        moon = lista[0]
        self.assertEqual((moon["titulo"], moon["anio"], moon["score"], moon["duracion"], moon["directores"], moon["generos"]),
                         ("Luz de luna", "2016", 7.4, 111, ["Barry Jenkins"], ["Drama"]))
        # solo plataformas por suscripción en la Argentina (alquiler no)
        self.assertEqual([p["nombre"] for p in moon["plataformas"]], ["Netflix", "MUBI"])
        self.assertEqual(moon["poster"], "/moon.jpg")
        self.assertIsNone(lista[1]["poster"])                      # una ruta rara no se usa
        self.assertEqual(lista[1]["plataformas"], [])
        # «Homonima» de 1999 no es la de 2010: sin match antes que match equivocado
        self.assertEqual(sorted(st["sin_match"]), ["Homonima", "Peli Que No Existe"])
        self.assertEqual((st["total"], st["con_id"], st["con_plataforma"], st["nuevas"], st["pendientes"]), (4, 2, 1, 4, 0))
        guardado = self.cache.read_text(encoding="utf-8")
        self.assertNotIn("tok", guardado)
        self.assertTrue(json.loads(guardado)["https://boxd.it/zzzz"]["sin_match"])

    def test_segunda_corrida_no_pide_nada_y_refresca_de_a_poco(self):
        catalogo.armar(self.csv, self.cache, "tok", pedir=api([]), hoy="2027-01-01")
        log = []
        lista, st = catalogo.armar(self.csv, self.cache, "tok", pedir=api(log), hoy="2027-01-03")
        self.assertEqual((log, st["pedidos"], len(lista)), ([], 0, 2))
        # a la semana se vuelven a pedir las fichas (las plataformas cambian); lo no encontrado, recién al mes
        FICHAS["376867"]["watch/providers"]["results"]["AR"]["flatrate"] = [{"provider_name": "Max"}]
        try:
            log = []
            lista, st = catalogo.armar(self.csv, self.cache, "tok", pedir=api(log), hoy="2027-01-09")
            self.assertEqual(sorted(log), ["/movie/376867", "/movie/655"])
            self.assertEqual([p["nombre"] for p in lista[0]["plataformas"]], ["Max"])
            log = []
            catalogo.armar(self.csv, self.cache, "tok", pedir=api(log), hoy="2027-02-05")
            self.assertEqual(log.count("/search/movie"), 4)        # 2 no encontradas x 2 intentos
        finally:
            FICHAS["376867"]["watch/providers"]["results"]["AR"]["flatrate"] = [{"provider_name": "Netflix"}, {"provider_name": "MUBI"}]

    def test_titulo_en_ingles_se_encuentra_en_el_segundo_intento(self):
        self.csv.write_text("Date,Name,Year,Letterboxd URI\n2024-01-01,Fallen Leaves,2023,https://boxd.it/fl\n", encoding="utf-8")
        log = []
        lista, st = catalogo.armar(self.csv, self.cache, "tok", pedir=api(log), hoy="2027-01-01")
        self.assertEqual(([e["tmdb_id"] for e in lista], st["sin_match"]), (["986"], []))
        self.assertEqual(log, ["/search/movie", "/search/movie", "/movie/986"])

    def test_tope_de_refresco_por_corrida(self):
        filas = catalogo.leer_csv(self.csv)
        cache = {}
        catalogo.actualizar(filas, cache, "tok", pedir=api([]), hoy="2027-01-01")
        log = []
        st = catalogo.actualizar(filas, cache, "tok", pedir=api(log), hoy="2027-01-20", max_refresco=1)
        self.assertEqual((len(log), st["refrescadas"]), (1, 1))

    def test_sin_token_usa_la_cache_y_token_invalido_no_la_pisa(self):
        catalogo.armar(self.csv, self.cache, "tok", pedir=api([]), hoy="2027-01-01")
        antes = self.cache.read_text(encoding="utf-8")
        lista, st = catalogo.armar(self.csv, self.cache, "", hoy="2027-03-01")
        self.assertEqual((len(lista), st["pedidos"]), (2, 0))
        lista, st = catalogo.armar(self.csv, self.cache, "malo", pedir=lambda r, p: (401, None), hoy="2027-03-01")
        self.assertTrue(st["invalido"])
        self.assertEqual((len(lista), self.cache.read_text(encoding="utf-8")), (2, antes))


SALA = dict(corto="Gaumont", barrio="San Nicolás", lat=-34.6, lon=-58.3, url="https://x", alcance="semana", cobertura="completa", con_datos=True)


class CatalogoEnLaPantalla(unittest.TestCase):
    def _dataset(self, **mas):
        film = dict(titulo="LUZ DE LUNA", duracion=None, genero=None, director=None, elenco=None, sinopsis=None, origen=None,
                    original=None, score=None, rt=None, rt_pub=None, rt_url=None, tmdb_id="376867",
                    cines={"g": {"2027-01-01": [{"h": "20:00", "fmt": "", "lang": ""}]}})
        cat = [dict(tmdb_id="376867", titulo="Luz de luna", anio="2016", score=7.4, generos=["Drama"], plataformas=[], directores=[]),
               dict(tmdb_id="655", titulo="Paris, Texas", titulo_en="Paris, Texas", titulo_original="Paris, Texas", titulo_local=None,
                    anio="1984", score=8.1, generos=["Drama", "Romance"], imdb_id="tt0087884", directores=["Wim Wenders"], duracion=145,
                    poster="/p.jpg", plataformas=[{"nombre": "MUBI", "url": "https://www.themoviedb.org/movie/655/watch?locale=AR"}])]
        return dict(films={"LUZ DE LUNA": film}, days=["2027-01-01"], salas={"g": SALA}, relevado="01/01/2027 11:00", catalogo=cat, **mas)

    def test_la_que_esta_en_cartel_no_se_duplica_y_la_otra_entra_sin_horarios(self):
        F = vista.armar(self._dataset())["F"]
        self.assertEqual(list(F), ["LUZ DE LUNA", "cat:655"])
        self.assertEqual(F["LUZ DE LUNA"]["ca"], 1)
        p = F["cat:655"]
        self.assertEqual((p["t"], p["g"], p["d"], p["m"], p["y"], p["ca"], p["h"]),
                         ("Paris, Texas", "Drama y romance", "Wim Wenders", 145, "1984", 2, {}))
        self.assertEqual(p["p"], [["MUBI", "https://www.themoviedb.org/movie/655/watch?locale=AR"]])
        self.assertEqual(p["lb"], "https://letterboxd.com/tmdb/655/")
        self.assertEqual(p["n"][0][0], "8,1")
        self.assertNotIn("po", p)                                  # afiches de TMDb: solo si se pide

    def test_afiches_de_tmdb_solo_con_la_opcion(self):
        self.assertEqual(vista.armar(self._dataset(afiches_tmdb=True))["F"]["cat:655"]["po"], "/p.jpg")

    def test_sin_catalogo_todo_sigue_igual(self):
        d = self._dataset()
        d.pop("catalogo")
        F = vista.armar(d)["F"]
        self.assertEqual(list(F), ["LUZ DE LUNA"])
        self.assertNotIn("ca", F["LUZ DE LUNA"])

    def test_pagina_trae_la_vista_en_casa(self):
        html = vista.pagina(self._dataset(), notas={})
        self.assertIn('id="v4"', html)
        self.assertIn('"cat:655"', html)
        self.assertIn("Veo en casa", html)


if __name__ == "__main__":
    unittest.main()
