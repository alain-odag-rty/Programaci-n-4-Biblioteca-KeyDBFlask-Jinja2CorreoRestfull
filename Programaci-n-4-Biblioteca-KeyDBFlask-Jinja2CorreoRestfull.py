
import os
import requests
import subprocess
import sys
import time

from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

from flask import (
    Flask, render_template, request,
    redirect, url_for, flash
)

from flask_mail import Mail
from tasks import enviar_correo


# Aplicación Flask

app = Flask(__name__)

app.secret_key = os.getenv(
    "SECRET_KEY",
    "clave-desarrollo"
)


# Configuración de la API

API_URL = os.getenv(
    "API_URL",
    "http://127.0.0.1:5001"
).rstrip("/")


# Iniciar API REST automáticamente

def iniciar_api():

    carpeta_api = Path(__file__).parent / "api"
    archivo_api = carpeta_api / "api.py"

    if not archivo_api.exists():

        raise FileNotFoundError(
            f"No se encontró el archivo de la API: {archivo_api}"
        )

    print("Iniciando API REST...")

    proceso_api = subprocess.Popen(
        [sys.executable, str(archivo_api)],
        cwd=str(carpeta_api)
    )

    # Esperar a que la API esté disponible

    for intento in range(20):

        if proceso_api.poll() is not None:

            raise RuntimeError(
                "La API REST se cerró inesperadamente."
            )

        try:

            respuesta = requests.get(
                f"{API_URL}/books",
                timeout=2
            )

            if respuesta.status_code == 200:

                print("API REST iniciada correctamente.")

                return proceso_api

        except requests.RequestException:
            pass

        time.sleep(1)

    proceso_api.terminate()
    proceso_api.wait()

    raise RuntimeError(
        "No se pudo iniciar la API REST."
    )



# Clase para manejar errores de la API

class ErrorAPI(Exception):
    pass


# Función para realizar solicitudes HTTP

def solicitar_api(metodo, ruta, **kwargs):

    try:

        respuesta = requests.request(
            metodo,
            f"{API_URL}{ruta}",
            timeout=5,
            **kwargs
        )

    except requests.RequestException as e:

        raise ConnectionError(
            f"No se pudo conectar con la API: {e}"
        )

    try:

        datos = respuesta.json()

    except ValueError:

        raise ErrorAPI(
            "La API devolvió una respuesta inválida."
        )

    if not respuesta.ok:

        mensaje = datos.get(
            "error",
            "Ocurrió un error al comunicarse con la API."
        )

        raise ErrorAPI(mensaje)

    return datos


# Configuración del correo

app.config["MAIL_SERVER"] = os.getenv("MAIL_SERVER")

app.config["MAIL_PORT"] = int(
    os.getenv("MAIL_PORT", 587)
)

app.config["MAIL_USERNAME"] = os.getenv("MAIL_USERNAME")
app.config["MAIL_PASSWORD"] = os.getenv("MAIL_PASSWORD")

app.config["MAIL_USE_TLS"] = (
    os.getenv("MAIL_USE_TLS", "True").lower() == "true"
)

app.config["MAIL_USE_SSL"] = (
    os.getenv("MAIL_USE_SSL", "False").lower() == "true"
)

app.config["MAIL_DEFAULT_SENDER"] = os.getenv("MAIL_USERNAME")


# Flask-Mail

mail = Mail(app)


# Programar correos con Celery

def programar_correo(asunto, mensaje):

    destinatario = os.getenv("MAIL_RECIPIENT")

    if not destinatario:

        flash(
            "La operación se realizó, pero no hay "
            "un destinatario de correo configurado.",
            "warning"
        )

        return False

    try:

        enviar_correo.delay(
            destinatario,
            asunto,
            mensaje
        )

        return True

    except Exception as e:

        print("Error al programar el correo:", e)

        flash(
            "La operación se realizó correctamente, "
            "pero no se pudo programar el envío del correo.",
            "warning"
        )

        return False


# Lista de libros

@app.route("/")
def inicio():

    termino = request.args.get(
        "buscar", ""
    ).strip()

    try:

        # Consultar todos los libros en la API

        libros = solicitar_api(
            "GET",
            "/books"
        )

        # Buscar libros

        if termino:

            termino_busqueda = termino.casefold()

            libros = [
                libro for libro in libros
                if termino_busqueda in libro["titulo"].casefold()
                or termino_busqueda in libro["autor"].casefold()
                or termino_busqueda in libro["genero"].casefold()
            ]

        return render_template(
            "index.html",
            libros=libros,
            termino=termino
        )

    except (ErrorAPI, ConnectionError) as e:

        flash(
            f"Error al consultar los libros: {e}",
            "danger"
        )

        return render_template(
            "index.html",
            libros=[],
            termino=termino
        )


# Agregar libro

@app.route("/agregar", methods=["GET", "POST"])
def agregar():

    if request.method == "POST":

        titulo = request.form.get("titulo", "").strip()
        autor = request.form.get("autor", "").strip()
        genero = request.form.get("genero", "").strip()
        estado = request.form.get("estado", "").strip()

        # Validar campos

        if not titulo or not autor or not genero:

            flash(
                "Todos los campos son obligatorios.",
                "danger"
            )

            return render_template("agregar.html")

        if estado not in ["leído", "no leído"]:

            flash(
                "Seleccione un estado válido.",
                "danger"
            )

            return render_template("agregar.html")

        try:

            # Enviar libro a la API

            libro = solicitar_api(
                "POST",
                "/books",
                json={
                    "titulo": titulo,
                    "autor": autor,
                    "genero": genero,
                    "estado": estado
                }
            )

            # Programar correo

            programar_correo(
                "Libro agregado a tu biblioteca",
                f"""
Hola,

Tu libro se ha agregado correctamente a tu biblioteca personal.

Detalles del libro:

ID: {libro['id']}
Título: {libro['titulo']}
Autor: {libro['autor']}
Género: {libro['genero']}
Estado: {libro['estado']}

¡Gracias por utilizar nuestra aplicación!
"""
            )

            flash(
                "Libro agregado correctamente.",
                "success"
            )

            return redirect(url_for("inicio"))

        except (ErrorAPI, ConnectionError) as e:

            flash(
                f"No se pudo agregar el libro: {e}",
                "danger"
            )

    return render_template("agregar.html")


# Editar libro

@app.route("/editar/<int:id_libro>", methods=["GET", "POST"])
def editar(id_libro):

    try:

        # Obtener libro desde la API

        libro = solicitar_api(
            "GET",
            f"/books/{id_libro}"
        )

        if request.method == "POST":

            titulo = request.form.get("titulo", "").strip()
            autor = request.form.get("autor", "").strip()
            genero = request.form.get("genero", "").strip()
            estado = request.form.get("estado", "").strip()

            # Validar campos

            if not titulo or not autor or not genero:

                flash(
                    "Todos los campos son obligatorios.",
                    "danger"
                )

                return render_template(
                    "editar.html",
                    libro=libro
                )

            if estado not in ["leído", "no leído"]:

                flash(
                    "Seleccione un estado válido.",
                    "danger"
                )

                return render_template(
                    "editar.html",
                    libro=libro
                )

            # Enviar actualización a la API

            solicitar_api(
                "PUT",
                f"/books/{id_libro}",
                json={
                    "titulo": titulo,
                    "autor": autor,
                    "genero": genero,
                    "estado": estado
                }
            )

            flash(
                "Libro actualizado correctamente.",
                "success"
            )

            return redirect(url_for("inicio"))

        return render_template(
            "editar.html",
            libro=libro
        )

    except (ErrorAPI, ConnectionError) as e:

        flash(
            f"No se pudo consultar o actualizar el libro: {e}",
            "danger"
        )

        return redirect(url_for("inicio"))


# Confirmar y eliminar libro

@app.route("/eliminar/<int:id_libro>", methods=["GET", "POST"])
def eliminar(id_libro):

    try:

        # Consultar libro en la API

        libro = solicitar_api(
            "GET",
            f"/books/{id_libro}"
        )

        if request.method == "POST":

            # Eliminar mediante DELETE

            solicitar_api(
                "DELETE",
                f"/books/{id_libro}"
            )

            # Programar correo

            programar_correo(
                "Libro eliminado de tu biblioteca",
                f"""
Hola,

Se ha eliminado un libro de tu biblioteca personal.

Detalles del libro:

ID: {libro['id']}
Título: {libro['titulo']}
Autor: {libro['autor']}
Género: {libro['genero']}

La operación se realizó correctamente.

¡Gracias por utilizar nuestra aplicación!
"""
            )

            flash(
                "Libro eliminado correctamente.",
                "success"
            )

            return redirect(url_for("inicio"))

        return render_template(
            "confirmar_eliminar.html",
            libro=libro
        )

    except (ErrorAPI, ConnectionError) as e:

        flash(
            f"No se pudo eliminar el libro: {e}",
            "danger"
        )

        return redirect(url_for("inicio"))


# Iniciar aplicación principal y API REST

if __name__ == "__main__":

    proceso_api = None

    try:

        # Inicia api rest

        proceso_api = iniciar_api()

        print("Iniciando aplicación principal...")

        # Iniciar Flask

        app.run(
            debug=True,
            port=5000,
            use_reloader=False
        )

    except KeyboardInterrupt:

        print("Aplicación detenida por el usuario.")

    except Exception as e:

        print("Error al iniciar la aplicación:", e)

    finally:

        # cierra api

        if proceso_api is not None:

            print("Cerrando API REST...")

            proceso_api.terminate()
            proceso_api.wait()

            print("API REST cerrada correctamente.")
