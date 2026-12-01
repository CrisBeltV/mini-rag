"""
rag_api.py — Capa de API (HTTP) del RAG.

Única responsabilidad: recibir peticiones, llamar a rag_logica y devolver la respuesta.
Aquí NO hay lógica de negocio: si mañana cambias FastAPI por otra cosa, rag_logica no cambia.

Todos los endpoints siguen el MISMO patrón:
    1. reciben la petición (ya validada por su esquema)
    2. guardan en una variable el resultado de UNA función de la lógica
    3. lo devuelven envuelto en el sobre común RespuestaAPI {exito, mensaje, datos}
Los errores también salen en ese sobre, con exito = false.

Arranque:   uvicorn app.rag_api:app --reload
  Interfaz web:          http://127.0.0.1:8000
  Documentos cargados:   http://127.0.0.1:8000/visor
  Swagger:               http://127.0.0.1:8000/docs
"""
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import rag_logica as logica
from app.rag_modelos import (
    BaseVectorial, Documento, ErrorBaseVectorial, ErrorProveedor, Pregunta, RagError, RespuestaAPI,
    ResultadoBusqueda, ResultadoChat, ResultadoIndexado, Salud,
)

app = FastAPI(
    title="mini-rag",
    version="1.0.0",
    description="Un RAG sencillo con forma de proyecto real: API → lógica → base vectorial.",
)

CARPETA_WEB = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=CARPETA_WEB), name="static")  # estilos.css y comun.js

# Qué código HTTP corresponde a cada error de la lógica
CODIGOS_HTTP = {
    ErrorBaseVectorial: 409,  # la base no está lista (hay que indexar)
    ErrorProveedor: 502,      # falló un servicio externo (el modelo)
}


# ======================================================= utilidades comunes

def obtener_base() -> BaseVectorial:
    """Inyección de dependencias: cada endpoint recibe la base vectorial desde aquí.
    Para usar una base real (pgvector, Azure AI Search...) solo se cambia esta función."""
    return BaseVectorial(logica.RUTA_BASE)


def respuesta_exitosa(datos, mensaje: str) -> RespuestaAPI:
    """Envuelve cualquier resultado de la lógica en el sobre común."""
    return RespuestaAPI(exito=True, mensaje=mensaje, datos=datos)


def respuesta_error(codigo_http: int, mensaje: str) -> JSONResponse:
    """Devuelve un error con el mismo sobre común (exito = false, datos = null)."""
    sobre = RespuestaAPI(exito=False, mensaje=mensaje, datos=None)
    return JSONResponse(status_code=codigo_http, content=sobre.model_dump())


# ==================================================== manejo de errores

@app.exception_handler(RagError)
def error_de_la_logica(_: Request, e: RagError) -> JSONResponse:
    """Errores esperados de la lógica (clave faltante, base vacía...)."""
    return respuesta_error(CODIGOS_HTTP.get(type(e), 400), str(e))


@app.exception_handler(RequestValidationError)
def error_de_validacion(_: Request, e: RequestValidationError) -> JSONResponse:
    """La petición no cumple el esquema (por ejemplo, pregunta vacía o k fuera de rango)."""
    detalle = "; ".join(f"{'.'.join(map(str, err['loc'][1:]))}: {err['msg']}" for err in e.errors())
    return respuesta_error(422, f"La petición no es válida. {detalle}")


@app.exception_handler(StarletteHTTPException)
def error_http(_: Request, e: StarletteHTTPException) -> JSONResponse:
    """Errores HTTP estándar, como una ruta que no existe (404)."""
    mensaje = "Esa ruta no existe. Revisa la URL o mira las rutas disponibles en /docs." if e.status_code == 404 else str(e.detail)
    return respuesta_error(e.status_code, mensaje)


@app.exception_handler(Exception)
def error_inesperado(_: Request, __: Exception) -> JSONResponse:
    """Cualquier otro error: no mostramos detalles internos al usuario."""
    return respuesta_error(500, "Ocurrió un error inesperado en el servidor. Revisa la consola de uvicorn.")


# ============================================================ endpoints

@app.get("/", include_in_schema=False)
def pagina_web() -> FileResponse:
    """Página principal: indexar, buscar y preguntar."""
    return FileResponse(CARPETA_WEB / "index.html")


@app.get("/visor", include_in_schema=False)
def pagina_visor() -> FileResponse:
    """Visor de los documentos cargados y sus trozos (consume GET /documents)."""
    return FileResponse(CARPETA_WEB / "visor.html")


@app.get("/health", response_model=RespuestaAPI[Salud], tags=["Sistema"], summary="Estado del servicio")
def health(base: BaseVectorial = Depends(obtener_base)) -> RespuestaAPI:
    """Proveedores activos (chat y embeddings) y cantidad de trozos indexados."""
    estado = logica.consultar_estado(base)
    return respuesta_exitosa(estado, "Servicio activo")


@app.post("/index", response_model=RespuestaAPI[ResultadoIndexado], tags=["Indexación"],
          summary="Indexar los documentos")
def indexar(base: BaseVectorial = Depends(obtener_base)) -> RespuestaAPI:
    """Lee data/docs, trocea, calcula los embeddings y los guarda en la base vectorial."""
    resultado = logica.indexar_documentos(base)
    return respuesta_exitosa(resultado, f"Se indexaron {resultado.trozos} trozos")


@app.get("/documents", response_model=RespuestaAPI[list[Documento]], tags=["Indexación"],
         summary="Ver los documentos cargados")
def documentos(base: BaseVectorial = Depends(obtener_base)) -> RespuestaAPI:
    """Lista los documentos de data/docs, su texto completo y los trozos en que quedaron indexados."""
    resultado = logica.listar_documentos(base)
    return respuesta_exitosa(resultado, f"Documentos cargados: {len(resultado)}")


@app.post("/search", response_model=RespuestaAPI[ResultadoBusqueda], tags=["Consulta"],
          summary="Buscar trozos parecidos (solo recuperación)")
def buscar(peticion: Pregunta, base: BaseVectorial = Depends(obtener_base)) -> RespuestaAPI:
    """Devuelve los k trozos más parecidos a la pregunta, con su puntaje. No llama al modelo."""
    resultado = logica.buscar(base, peticion.q, peticion.k)
    return respuesta_exitosa(resultado, f"Trozos recuperados: {len(resultado.resultados)}")


@app.post("/chat", response_model=RespuestaAPI[ResultadoChat], tags=["Consulta"],
          summary="Preguntar al modelo (RAG completo)")
def chat(peticion: Pregunta, base: BaseVectorial = Depends(obtener_base)) -> RespuestaAPI:
    """Recupera los trozos relevantes, arma el prompt y pide la respuesta al modelo."""
    resultado = logica.responder(base, peticion.q, peticion.k)
    return respuesta_exitosa(resultado, "Respuesta generada" if resultado.fuentes else "Sin trozos relevantes")
