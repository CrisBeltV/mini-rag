"""
rag_logica.py — Capa de LÓGICA del RAG (solo funciones; las clases están en rag_modelos.py).

No sabe nada de HTTP: la puede usar una API, un script o una tarea programada.
Tiene tres partes, en el orden en que fluye la información:

  1. Proveedores de IA  -> vectorizar(textos) y generar_respuesta(mensajes)
  2. Indexación         -> leer documentos, trocearlos, vectorizarlos y guardarlos
  3. Consulta (RAG)     -> recuperar trozos, armar el prompt y pedir la respuesta
"""
import os
from functools import lru_cache
from pathlib import Path

import numpy as np
import openai
from dotenv import load_dotenv

from app.rag_modelos import (
    BaseVectorial, Documento, ErrorBaseVectorial, ErrorProveedor, Fuente,
    ResultadoBusqueda, ResultadoChat, ResultadoIndexado, Salud, Trozo,
)

# ============================================================ configuración
# Todo lo que cambia entre ambientes (claves, modelos, umbrales) vive en .env,
# nunca en el código.
load_dotenv()

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_DOCS = RAIZ / "data" / "docs"
RUTA_BASE = RAIZ / "data" / "base_vectorial.json"

MAX_CARACTERES = 400  # tamaño máximo de un trozo
SOLAPAMIENTO = 60     # caracteres que se repiten entre trozos consecutivos de un párrafo largo
SCORE_MIN = float(os.getenv("SCORE_MIN", "0.30"))
MODELO_LOCAL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

SIN_RESPUESTA = "No encuentro eso en los documentos"
INSTRUCCION_SISTEMA = (
    "Eres el asistente interno de la empresa Nébula Andina S.A.S. "
    "Responde en español usando SOLO la información de los fragmentos que te entrega el usuario. "
    f'Si la respuesta no está en los fragmentos, responde exactamente: "{SIN_RESPUESTA}". '
    "No inventes datos. Cita el documento de donde sale cada dato entre corchetes, "
    "por ejemplo [vacaciones.txt]."
)


# ======================================================= 1. proveedores de IA

def _env(nombre: str, por_defecto: str = "") -> str:
    """Lee una variable del .env; si falta, explica cuál es."""
    valor = os.getenv(nombre, por_defecto).strip()
    if not valor:
        raise ErrorProveedor(f"Falta la variable {nombre} en el archivo .env (cópialo desde .env.example).")
    return valor


def _cliente_azure() -> openai.AzureOpenAI:
    return openai.AzureOpenAI(
        azure_endpoint=_env("AZURE_OPENAI_ENDPOINT"),
        api_key=_env("AZURE_OPENAI_API_KEY"),
        api_version=_env("AZURE_OPENAI_API_VERSION", "2024-10-21"),
    )


def _cliente_chat() -> tuple[openai.OpenAI, str]:
    """Devuelve (cliente, modelo) según CHAT_PROVIDER. Los dos clientes tienen la misma interfaz."""
    proveedor = os.getenv("CHAT_PROVIDER", "azure").strip().lower()
    if proveedor == "azure":
        return _cliente_azure(), _env("AZURE_CHAT_DEPLOYMENT")  # en Azure, "model" = nombre del despliegue
    if proveedor == "openai_compat":
        url = _env("OPENAI_BASE_URL")
        clave = os.getenv("OPENAI_API_KEY", "").strip()
        if not clave and "localhost" not in url:
            raise ErrorProveedor("Falta la variable OPENAI_API_KEY en el archivo .env.")
        return openai.OpenAI(base_url=url, api_key=clave or "local"), _env("CHAT_MODEL")
    raise ErrorProveedor(f"CHAT_PROVIDER='{proveedor}' no es válido. Usa 'azure' u 'openai_compat'.")


def _llamar(funcion, recurso: str):
    """Ejecuta una llamada al SDK de OpenAI y traduce sus errores a mensajes claros."""
    try:
        return funcion()
    except openai.AuthenticationError:
        raise ErrorProveedor(f"La clave de API fue rechazada (401) al usar {recurso}. Revísala en .env.")
    except openai.NotFoundError:
        raise ErrorProveedor(
            f"No existe {recurso} (404). En Azure va el NOMBRE DEL DESPLIEGUE creado en Foundry, "
            "no el nombre del modelo."
        )
    except openai.APIConnectionError:
        raise ErrorProveedor(f"No se pudo conectar para usar {recurso}. Revisa la URL o que el servidor local esté encendido.")
    except openai.APIStatusError as e:
        raise ErrorProveedor(f"El proveedor respondió con error {e.status_code} al usar {recurso}: {e.message}")


@lru_cache(maxsize=1)  # el modelo local se carga una sola vez (la primera descarga ~470 MB)
def _modelo_local():
    from sentence_transformers import SentenceTransformer  # import lento: solo si se usa
    return SentenceTransformer(MODELO_LOCAL)


def vectorizar(textos: list[str]) -> np.ndarray:
    """Convierte textos en vectores de norma 1 (una fila por texto).
    Con norma 1, el producto punto entre dos vectores es su similitud coseno."""
    proveedor = os.getenv("EMBED_PROVIDER", "local").strip().lower()
    if proveedor == "local":
        matriz = _modelo_local().encode(textos)
    elif proveedor == "azure":
        cliente, despliegue = _cliente_azure(), _env("AZURE_EMBED_DEPLOYMENT")
        r = _llamar(lambda: cliente.embeddings.create(model=despliegue, input=textos),
                    f"el despliegue de embeddings '{despliegue}'")
        matriz = [d.embedding for d in r.data]
    else:
        raise ErrorProveedor(f"EMBED_PROVIDER='{proveedor}' no es válido. Usa 'local' o 'azure'.")
    matriz = np.asarray(matriz, dtype=np.float32)
    return matriz / np.linalg.norm(matriz, axis=1, keepdims=True)


def generar_respuesta(mensajes: list[dict]) -> str:
    """Envía los mensajes al modelo de chat configurado y devuelve su texto."""
    cliente, modelo = _cliente_chat()
    r = _llamar(lambda: cliente.chat.completions.create(model=modelo, messages=mensajes), f"el modelo '{modelo}'")
    return r.choices[0].message.content or ""


def consultar_estado(base: BaseVectorial) -> Salud:
    """Qué proveedores están activos y cuántos trozos hay indexados (nunca muestra claves)."""
    chat = os.getenv("CHAT_PROVIDER", "azure").strip().lower()
    emb = os.getenv("EMBED_PROVIDER", "local").strip().lower()
    modelo_chat = os.getenv("AZURE_CHAT_DEPLOYMENT" if chat == "azure" else "CHAT_MODEL", "(sin configurar)")
    modelo_emb = MODELO_LOCAL if emb == "local" else os.getenv("AZURE_EMBED_DEPLOYMENT", "(sin configurar)")
    return Salud(chat=f"{chat} · {modelo_chat}", embeddings=f"{emb} · {modelo_emb}", trozos_indexados=base.contar())


# ============================================================ 2. indexación

def trocear(texto: str) -> list[str]:
    """Un trozo por párrafo; los párrafos largos se cortan en pedazos con solapamiento."""
    trozos = []
    for parrafo in texto.split("\n\n"):
        parrafo = " ".join(parrafo.split())  # quita saltos de línea y espacios repetidos
        if parrafo:
            trozos.extend(_partir_parrafo(parrafo))
    return trozos


def _partir_parrafo(parrafo: str) -> list[str]:
    """Corta en pedazos de <= MAX_CARACTERES sin partir palabras. Cada pedazo repite
    las últimas palabras del anterior, para no perder una idea que quedó en el corte."""
    if len(parrafo) <= MAX_CARACTERES:
        return [parrafo]
    pedazos, actual = [], []
    for palabra in parrafo.split():
        if actual and len(" ".join(actual + [palabra])) > MAX_CARACTERES:
            pedazos.append(" ".join(actual))
            cola = []
            while actual and len(" ".join([actual[-1]] + cola)) <= SOLAPAMIENTO:
                cola.insert(0, actual.pop())
            actual = cola
        actual.append(palabra)
    pedazos.append(" ".join(actual))
    return pedazos


def indexar_documentos(base: BaseVectorial) -> ResultadoIndexado:
    """Lee data/docs/*.txt, trocea, vectoriza y guarda todo en la base vectorial."""
    trozos = []
    for ruta in sorted(CARPETA_DOCS.glob("*.txt")):
        for texto in trocear(ruta.read_text(encoding="utf-8")):
            trozos.append({"id": len(trozos), "documento": ruta.name, "texto": texto})
    if not trozos:
        raise ErrorBaseVectorial(f"No hay archivos .txt en {CARPETA_DOCS}.")

    vectores = vectorizar([t["texto"] for t in trozos])
    for trozo, vector in zip(trozos, vectores):
        trozo["vector"] = [round(float(x), 6) for x in vector]
    base.reemplazar_todo(trozos)
    return ResultadoIndexado(trozos=len(trozos), dimension=int(vectores.shape[1]))


def listar_documentos(base: BaseVectorial) -> list[Documento]:
    """Los documentos de data/docs, con los trozos que tienen en la base vectorial."""
    registros = base.listar()
    documentos = []
    for ruta in sorted(CARPETA_DOCS.glob("*.txt")):
        texto = ruta.read_text(encoding="utf-8")
        trozos = [Trozo(id=r["id"], texto=r["texto"]) for r in registros if r["documento"] == ruta.name]
        documentos.append(Documento(nombre=ruta.name, caracteres=len(texto), texto=texto, trozos=trozos))
    return documentos


# ========================================================= 3. consulta (RAG)

def buscar(base: BaseVectorial, pregunta: str, k: int = 3) -> ResultadoBusqueda:
    """RECUPERACIÓN: vectoriza la pregunta y trae los k trozos más parecidos."""
    vector = vectorizar([pregunta])[0]  # mismo modelo que se usó para indexar
    similares = base.buscar_similares(vector, k)
    fuentes = [Fuente(**r, supera_umbral=r["puntaje"] >= SCORE_MIN) for r in similares]
    return ResultadoBusqueda(umbral=SCORE_MIN, resultados=fuentes)


def armar_prompt(pregunta: str, fuentes: list[Fuente]) -> list[dict]:
    """AUMENTACIÓN: pega los trozos recuperados dentro del prompt."""
    fragmentos = "\n\n".join(
        f"[{i}] (documento: {f.documento})\n{f.texto}" for i, f in enumerate(fuentes, start=1)
    )
    return [
        {"role": "system", "content": INSTRUCCION_SISTEMA},
        {"role": "user", "content": f"Fragmentos:\n\n{fragmentos}\n\nPregunta: {pregunta}"},
    ]


def responder(base: BaseVectorial, pregunta: str, k: int = 3) -> ResultadoChat:
    """GENERACIÓN: el flujo RAG completo."""
    fuentes = [f for f in buscar(base, pregunta, k).resultados if f.supera_umbral]
    if not fuentes:  # nada relevante: no gastamos una llamada al modelo
        return ResultadoChat(respuesta=SIN_RESPUESTA, fuentes=[], prompt_enviado=None)
    mensajes = armar_prompt(pregunta, fuentes)
    return ResultadoChat(respuesta=generar_respuesta(mensajes), fuentes=fuentes, prompt_enviado=mensajes)
