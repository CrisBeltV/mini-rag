"""
rag_modelos.py — Todas las CLASES del proyecto, en un solo lugar.

  1. Errores           -> los problemas esperados, con mensaje en español
  2. Esquemas          -> los "contratos" de datos: qué entra y qué sale de la API
  3. BaseVectorial     -> el acceso a la base de datos vectorial (aquí, simulada)

Las otras capas solo IMPORTAN estas clases; aquí no hay lógica de negocio ni HTTP.
"""
import json
from pathlib import Path
from typing import Generic, TypeVar

import numpy as np
from pydantic import BaseModel, Field


# ================================================================ 1. errores

class RagError(Exception):
    """Error esperado, con un mensaje en español listo para mostrar al usuario."""


class ErrorProveedor(RagError):
    """Falla de configuración o de comunicación con el modelo (clave, despliegue, red...)."""


class ErrorBaseVectorial(RagError):
    """La base vectorial está vacía o no es compatible con el modelo de embeddings actual."""


# ============================================================== 2. esquemas

T = TypeVar("T")


class RespuestaAPI(BaseModel, Generic[T]):
    """Sobre común de TODAS las respuestas de la API, también de los errores.
    Quien consume la API siempre revisa lo mismo: ¿exito?, ¿mensaje?, ¿datos?"""
    exito: bool
    mensaje: str
    datos: T | None = None


class Pregunta(BaseModel):
    """Lo que el usuario envía para buscar o preguntar."""
    q: str = Field(min_length=1, description="La pregunta", examples=["¿Cuántos días de vacaciones tengo al año?"])
    k: int = Field(3, ge=1, le=10, description="Cuántos trozos recuperar")


class Fuente(BaseModel):
    """Un trozo de documento recuperado de la base vectorial."""
    id: int
    documento: str
    texto: str
    puntaje: float = Field(description="Similitud coseno con la pregunta (de -1 a 1)")
    supera_umbral: bool


class Mensaje(BaseModel):
    """Un mensaje del prompt que se envía al modelo de chat."""
    role: str
    content: str


class Salud(BaseModel):
    """Estado del servicio."""
    chat: str
    embeddings: str
    trozos_indexados: int


class Trozo(BaseModel):
    """Un pedazo de documento tal como quedó guardado en la base vectorial."""
    id: int
    texto: str


class Documento(BaseModel):
    """Un documento de data/docs con los trozos en que quedó indexado."""
    nombre: str
    caracteres: int
    texto: str
    trozos: list[Trozo] = Field(description="Vacío si todavía no se ha indexado")


class ResultadoIndexado(BaseModel):
    """Resumen de una indexación."""
    trozos: int
    dimension: int


class ResultadoBusqueda(BaseModel):
    """Los trozos más parecidos a la pregunta (solo recuperación)."""
    umbral: float
    resultados: list[Fuente]


class ResultadoChat(BaseModel):
    """La respuesta del RAG completo."""
    respuesta: str
    fuentes: list[Fuente]
    prompt_enviado: list[Mensaje] | None = Field(description="null si no se llamó al modelo")


# ========================================================= 3. base vectorial

class BaseVectorial:
    """SIMULACIÓN de una base de datos vectorial usando un archivo plano (JSON).

    Cada registro es como una fila de una tabla: {id, documento, texto, vector}.

    En un proyecto real esta clase se conectaría a PostgreSQL + pgvector, Azure AI Search,
    Qdrant, etc. Lo importante es su CONTRATO (los métodos públicos): si cambias el archivo
    por una base real, solo reescribes esta clase y el resto del código no se entera.

    Lo mismo en PostgreSQL + pgvector se vería así:
        CREATE TABLE trozos (id int PRIMARY KEY, documento text, texto text, vector vector(384));
        SELECT id, documento, texto, 1 - (vector <=> :pregunta) AS puntaje
        FROM trozos ORDER BY vector <=> :pregunta LIMIT :k;
    """

    def __init__(self, ruta: Path):
        self.ruta = ruta

    def reemplazar_todo(self, registros: list[dict]) -> None:
        """Borra el contenido anterior y guarda los registros nuevos."""
        self.ruta.write_text(json.dumps(registros, ensure_ascii=False), encoding="utf-8")

    def contar(self) -> int:
        """Cuántos registros (trozos) hay guardados."""
        return len(self._leer()) if self.ruta.exists() else 0

    def listar(self) -> list[dict]:
        """Todos los registros, sin el vector (para revisar qué hay guardado)."""
        if not self.ruta.exists():
            return []
        return [{"id": r["id"], "documento": r["documento"], "texto": r["texto"]} for r in self._leer()]

    def buscar_similares(self, vector: np.ndarray, k: int) -> list[dict]:
        """Los k registros más parecidos al vector, del más al menos parecido."""
        registros = self._leer()
        matriz = np.array([r["vector"] for r in registros], dtype=np.float32)
        if matriz.shape[1] != vector.shape[0]:
            raise ErrorBaseVectorial(
                f"La base tiene vectores de {matriz.shape[1]} dimensiones y el modelo actual produce "
                f"{vector.shape[0]}. ¿Cambiaste EMBED_PROVIDER? Vuelve a indexar."
            )
        puntajes = matriz @ vector               # producto punto = similitud coseno (todo tiene norma 1)
        mejores = np.argsort(-puntajes)[:k]      # posiciones de los k puntajes más altos
        return [
            {"id": registros[i]["id"], "documento": registros[i]["documento"],
             "texto": registros[i]["texto"], "puntaje": round(float(puntajes[i]), 4)}
            for i in mejores
        ]

    def _leer(self) -> list[dict]:
        if not self.ruta.exists():
            raise ErrorBaseVectorial("La base vectorial está vacía. Indexa los documentos primero (POST /index).")
        return json.loads(self.ruta.read_text(encoding="utf-8"))
