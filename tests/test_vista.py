"""Pantalla nueva: datos bien armados, nada inventado y página completa."""
import json
import unittest

from carteleras import tmdb, vista

SALA = dict(corto="Gaumont", barrio="San Nicolás", lat=-34.6, lon=-58.3, url="https://x", alcance="semana", cobertura="completa", con_datos=True)


def film(titulo, **mas):
    base = dict(titulo=titulo, duracion=None, genero=None, director=None, elenco=None, sinopsis=None, origen=None, original=None,
                score=None, rt=None, rt_pub=None, rt_url=None, tmdb_id=None, cines={"g": {"2027-01-01": [{"h": "20:00", "fmt": "", "lang": ""}]}})
    return dict(base, **mas)


def dataset(**films):
    return dict(films=films, days=["2027-01-01", "2027-01-02"], salas={"g": SALA}, relevado="01/01/2027 11:00")


class Vista(unittest.TestCase):
    def test_titulos(self):
        t = lambda *a, **k: vista.titulo_legible(film(*a, **k))  # noqa: E731
        self.assertEqual(t("DUNA: PARTE TRES", original="Dune: Part Three"), "Duna: Parte tres")
        self.assertEqual(t("LA NUEVA FOCKER", sinopsis="Henry, hijo de Greg y Pam Focker, se casa."), "La nueva Focker")
        self.assertEqual(t("PUEDES VERLO TODO", sinopsis="Un equipo rueda PUEDES VERLO TODO en San José."), "Puedes verlo todo")
        self.assertEqual(t("Yo, Narciso"), "Yo, Narciso")
        self.assertEqual(t("BICHOS DEL MAR", sinopsis="Un barco en Mar del Plata."), "Bichos del mar")

    def test_duracion_y_resumen(self):
        self.assertEqual([vista.minutos(x) for x in ("2h 30m", "127 min", "1h", "", None, "s/d")], [150, 127, 60, None, None, None])
        self.assertEqual(vista.resumen("Uno. " * 100, 100)[-1], ".")
        self.assertLessEqual(len(vista.resumen("palabra " * 100, 100)), 101)

    def test_horarios_ordenados_con_trasnoche_al_final(self):
        filas = [{"h": h} for h in ("00:30", "22:00", "14:00", "22:00")]
        v = vista.armar(dataset(A=film("A", cines={"g": {"2027-01-02": filas}})))
        self.assertEqual(v["F"]["A"]["h"], {"g": ["", "14:00 22:00 00:30"]})

    def test_lo_que_falta_no_aparece(self):
        f = vista.armar(dataset(A=film("A")))["F"]["A"]
        self.assertEqual(set(f), {"t", "h"})

    def test_parecidas_con_motivo_real(self):
        v = vista.armar(dataset(A=film("A", sinopsis="Un soldado."), B=film("B", sinopsis="Tras la guerra."), C=film("C", sinopsis="Un gato."),
                                D=film("D", director="Ana Paz"), E=film("E", director="ANA PAZ")))
        self.assertEqual(v["F"]["A"]["q"], [["B", "También la atraviesa una guerra"]])
        self.assertEqual(v["F"]["D"]["q"], [["E", "También la dirige Ana Paz"]])
        self.assertNotIn("q", v["F"]["C"])

    def test_notas_mandan_y_no_llevan_a_peliculas_fuera_de_cartel(self):
        notas = {"A": dict(titulo="Bien", genero="Drama", letterboxd="a", imdb="tt1", parecidas=[["Z", "x"]], criticas=[], plataformas=[])}
        f = vista.armar(dataset(A=film("A")), notas)["F"]["A"]
        self.assertEqual((f["t"], f["g"], f["lb"], "q" in f), ("Bien", "Drama", "https://letterboxd.com/film/a/", False))

    def test_pagina(self):
        html = vista.pagina(dataset(A=film("A", sinopsis="</script><b>")), {})
        self.assertTrue(html.startswith("<!DOCTYPE html>"))
        self.assertNotIn("</script><b>", html)
        for marca in ("/*DATA*/", "/*WATCHLIST*/", "/*AFICHES*/"):
            self.assertNotIn(marca, html)
        self.assertIn("cruzarWatchlist", html)

    def test_firma_en_la_plantilla(self):
        self.assertIn('Desarrollado por <a href="https://molinajp.com"', vista.PLANTILLA.read_text(encoding="utf-8"))

    def test_notas_del_repo(self):
        notas = json.loads(vista.NOTAS.read_text(encoding="utf-8"))
        html = vista.PLANTILLA.read_text(encoding="utf-8")
        for k, n in notas.items():
            self.assertIn("\n" + n["afiche"] + ":bg(", html, k)
            self.assertFalse({"puntaje", "score"} & set(n))

    def test_extras_de_tmdb(self):
        d = {"genres": [{"id": 27}, {"id": 1}], "imdb_id": "tt123", "watch/providers": {"results": {"AR": {
            "link": "https://www.themoviedb.org/movie/1/watch?locale=AR", "flatrate": [{"provider_name": "MUBI"}, {"provider_name": "MUBI"}]}}}}
        e = tmdb._extras(d)
        self.assertEqual((e["generos_tmdb"], e["imdb_id"], [p["nombre"] for p in e["plataformas"]]), (["Terror"], "tt123", ["MUBI"]))
        self.assertEqual(tmdb._extras({}), {"generos_tmdb": [], "imdb_id": None, "plataformas": []})


if __name__ == "__main__":
    unittest.main()
