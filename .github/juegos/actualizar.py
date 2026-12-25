"""Pone 3 juegos de itch.io en el README, según juegos.json.

modo "elegidos":  los que aparecen en la lista "elegidos".
modo "recientes": los 3 primeros del perfil de itch.io.
"""
import html
import io
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image, ImageDraw, ImageFont, ImageOps

PERFIL = "https://nexus-chaser.itch.io/"
CUANTOS = 3
AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent.parent
CONFIG = RAIZ / "juegos.json"
README = RAIZ / "README.md"
PORTADAS = RAIZ / "portadas"
PROPIAS = PORTADAS / "propias"
ORIGEN = PORTADAS / "origen.json"
INICIO, FIN = "<!-- juegos:inicio -->", "<!-- juegos:fin -->"
ANCHO, ALTO, BARRA, RADIO = 630, 500, 92, 24


def salir(mensaje):
    # La revisión diaria no debe mandar correos de error si itch.io no responde.
    diaria = os.environ.get("GITHUB_EVENT_NAME") == "schedule"
    print(f"::{'warning' if diaria else 'error'}::{mensaje}")
    sys.exit(0 if diaria else 1)


def bajar(url, dominio):
    partes = urlparse(url)
    host = partes.hostname or ""
    if partes.scheme != "https" or not (host == dominio or host.endswith("." + dominio)):
        raise ValueError(f"dirección no permitida: {url}")
    peticion = urllib.request.Request(url, headers={"User-Agent": "readme-juegos/1.0"})
    with urllib.request.urlopen(peticion, timeout=30) as respuesta:
        return respuesta.read(20_000_000)


def leer_perfil():
    pagina = bajar(PERFIL, "itch.io").decode("utf-8", "replace")
    juegos = []
    for celda in re.split(r'<div[^>]*class="game_cell', pagina)[1:]:
        titulo = re.search(r'<a\b([^>]*class="title game_link"[^>]*)>([^<]+)</a>', celda)
        enlace = titulo and re.search(r'href="(https://[a-z0-9-]+\.itch\.io/[a-z0-9_-]+)"', titulo[1])
        if not enlace:
            continue
        mini = re.search(r'data-lazy_src="([^"]+)"', celda)
        juegos.append({
            "titulo": html.unescape(titulo[2]).strip(),
            "url": enlace[1],
            "id": enlace[1].rsplit("/", 1)[1],
            "mini": html.unescape(mini[1]) if mini else "",
        })
    return juegos


def clave(texto):
    return re.sub(r"[\W_]+", "", texto.casefold())


def elegir(config, juegos):
    modo = config.get("modo")
    if modo == "recientes":
        return juegos[:CUANTOS]
    if modo != "elegidos":
        salir('El modo de juegos.json debe ser "elegidos" o "recientes".')
    salida = []
    for nombre in config.get("elegidos", [])[:CUANTOS]:
        juego = next((j for j in juegos if clave(nombre) in (clave(j["titulo"]), clave(j["id"]))), None)
        if not juego:
            salir(f'No encontré "{nombre}" en itch.io. Disponibles: ' + ", ".join(j["titulo"] for j in juegos))
        salida.append(juego)
    if not salida:
        salir('La lista "elegidos" de juegos.json está vacía.')
    return salida


def imagen_original(juego):
    propia = PROPIAS / f"{juego['id']}.png"
    if propia.exists():
        return propia.read_bytes()
    try:
        pagina = bajar(juego["url"], "itch.io").decode("utf-8", "replace")
        for meta in re.findall(r"<meta\b[^>]*>", pagina):
            if 'property="og:image"' in meta:
                url = re.search(r'content="([^"]+)"', meta)
                return bajar(html.unescape(url[1]), "itch.zone")
    except Exception as error:
        print(f"Uso la miniatura de {juego['titulo']}: {error}")
    return bajar(juego["mini"], "itch.zone")


def hacer_portada(juego, destino):
    foto = Image.open(io.BytesIO(imagen_original(juego)))
    foto.seek(0)
    foto = foto.convert("RGBA")
    fondo = Image.new("RGBA", foto.size, "#06283B")
    fondo.alpha_composite(foto)
    tarjeta = Image.new("RGB", (ANCHO, ALTO + BARRA), "#06283B")
    tarjeta.paste(ImageOps.fit(fondo.convert("RGB"), (ANCHO, ALTO), Image.LANCZOS), (0, 0))

    dibujo = ImageDraw.Draw(tarjeta)
    titulo, tamano = juego["titulo"], 40
    letra = ImageFont.truetype(str(AQUI / "Anta.ttf"), tamano)
    while letra.getlength(titulo) > ANCHO - 44 and tamano > 30:
        tamano -= 1
        letra = ImageFont.truetype(str(AQUI / "Anta.ttf"), tamano)
    while letra.getlength(titulo) > ANCHO - 44:
        titulo = titulo.rstrip("…")[:-1].rstrip() + "…"
    dibujo.text((ANCHO / 2, ALTO + BARRA / 2), titulo, font=letra, fill="white", anchor="mm")

    mascara = Image.new("L", (ANCHO * 4, (ALTO + BARRA) * 4), 0)
    ImageDraw.Draw(mascara).rounded_rectangle(
        (0, 0, ANCHO * 4 - 1, (ALTO + BARRA) * 4 - 1), RADIO * 4, fill=255)
    tarjeta.putalpha(mascara.resize(tarjeta.size, Image.LANCZOS))
    tarjeta.save(destino, optimize=True)


def main():
    try:
        config = json.loads(CONFIG.read_text("utf-8"))
    except ValueError as error:
        salir(f"juegos.json tiene un error de escritura: {error}")
    try:
        juegos = leer_perfil()
    except Exception as error:
        salir(f"No pude leer itch.io: {error}")
    if not juegos:
        salir("itch.io respondió, pero no encontré juegos. El README queda igual.")
    print(f"Leí {len(juegos)} juegos de itch.io.")

    seleccion = elegir(config, juegos)
    origen = json.loads(ORIGEN.read_text("utf-8")) if ORIGEN.exists() else {}
    lineas = []
    for juego in seleccion:
        destino = PORTADAS / f"{juego['id']}.png"
        marca = juego["titulo"] + " | " + juego["mini"]
        if not destino.exists() or origen.get(juego["id"]) != marca:
            hacer_portada(juego, destino)
            origen[juego["id"]] = marca
        lineas.append(f'  <a href="{juego["url"]}"><img src="portadas/{juego["id"]}.png" width="32%" '
                      f'alt="{html.escape(juego["titulo"])}"></a>')
    texto = README.read_text("utf-8")
    if texto.count(INICIO) != 1 or texto.count(FIN) != 1:
        salir("Faltan las marcas de los juegos en README.md.")
    antes, resto = texto.split(INICIO)
    despues = resto.split(FIN)[1]
    bloque = '\n<p align="center">\n' + "\n".join(lineas) + "\n</p>\n"
    README.write_text(antes + INICIO + bloque + FIN + despues, "utf-8", newline="\n")
    ORIGEN.write_text(json.dumps(origen, ensure_ascii=False, indent=2, sort_keys=True) + "\n", "utf-8", newline="\n")
    print(f'Modo {config["modo"]}: ' + ", ".join(j["titulo"] for j in seleccion))


if __name__ == "__main__":
    main()
