# mini-rag

Un RAG (*Retrieval-Augmented Generation*) sencillo, organizado como un proyecto real:
una capa de **API**, una capa de **lógica**, las **clases** en su propio módulo y una
**base vectorial** detrás de un contrato. Incluye una página web y la documentación Swagger.

Los documentos (`data/docs/*.txt`) son políticas internas de una empresa ficticia,
*Nébula Andina S.A.S.*: vacaciones, teletrabajo, viáticos, contraseñas y VPN, horarios,
incapacidades, licencias, equipos de cómputo y capacitación.

## Arquitectura

```
 navegador (página web o Swagger)
        │  HTTP + JSON  {exito, mensaje, datos}
        ▼
   rag_api.py       capa de API: recibe, llama a la lógica, envuelve la respuesta
        │
        ▼
   rag_logica.py    capa de lógica: trocear, vectorizar, buscar, armar el prompt
     │         │
     ▼         ▼
 BaseVectorial   Proveedores de IA            rag_modelos.py: todas las clases
 (archivo plano  (embeddings + chat:          (errores, esquemas y BaseVectorial),
  hoy; pgvector   Foundry, Groq o local)       usadas por las dos capas
  mañana)
```

```
mini-rag/
  app/rag_api.py           capa de API (FastAPI): endpoints y manejo de errores
  app/rag_logica.py        capa de lógica: solo funciones
  app/rag_modelos.py       todas las clases: errores, esquemas de entrada/salida, BaseVectorial
  app/static/index.html    página principal: indexar, buscar y preguntar
  app/static/visor.html    visor de los documentos cargados y sus trozos
  app/static/estilos.css   estilos compartidos por las dos páginas
  app/static/comun.js      función común para llamar a la API
  data/docs/*.txt          documentos de la empresa
  data/base_vectorial.json (se genera al indexar)
  .env.example             configuración de ejemplo
  requirements.txt
```

### El flujo de un RAG

1. **Indexar** (una vez): cada documento se parte en trozos, cada trozo se convierte en un
   vector (*embedding*) y se guarda en la base vectorial.
2. **Recuperar**: la pregunta se convierte en vector y se compara con todos los trozos
   (producto punto = similitud coseno, porque los vectores tienen norma 1).
3. **Aumentar**: los trozos más parecidos se pegan dentro del prompt.
4. **Generar**: el modelo responde usando solo esos trozos y cita el documento.

Si ningún trozo supera el umbral (`SCORE_MIN`), se responde *"No encuentro eso en los
documentos"* sin llamar al modelo.

### Respuestas: un mismo sobre para todo

Todos los endpoints siguen el mismo patrón:

```python
@app.post("/search", response_model=RespuestaAPI[ResultadoBusqueda], tags=["Consulta"])
def buscar(peticion: Pregunta, base: BaseVectorial = Depends(obtener_base)) -> RespuestaAPI:
    """Devuelve los k trozos más parecidos a la pregunta."""
    resultado = logica.buscar(base, peticion.q, peticion.k)      # 1. una función de la lógica
    return respuesta_exitosa(resultado, "Trozos recuperados: 3")  # 2. el sobre común
```

Y todas las respuestas, también los errores, tienen la misma forma:

```json
{ "exito": true,  "mensaje": "Trozos recuperados: 3", "datos": { "umbral": 0.3, "resultados": [ ... ] } }
{ "exito": false, "mensaje": "Falta la variable AZURE_OPENAI_API_KEY en el archivo .env ...", "datos": null }
```

Así, quien consume la API (la página web, otro servicio, una app móvil) siempre revisa lo mismo.

| Código | Cuándo |
|--------|--------|
| 200 | Todo bien |
| 409 | La base vectorial está vacía: hay que indexar |
| 404 | La ruta no existe |
| 422 | La petición no cumple el esquema (pregunta vacía, `k` fuera de rango) |
| 502 | Falló el proveedor del modelo (clave, despliegue, conexión) |
| 500 | Error inesperado (el detalle queda en la consola, no se muestra al usuario) |

### Sobre la base de datos

Aquí la base vectorial es **una simulación**: un archivo JSON donde cada registro es como una
fila `{id, documento, texto, vector}`. En un proyecto real sería una base de datos con soporte
de vectores, por ejemplo **PostgreSQL + pgvector**, **Azure AI Search**, Qdrant o Weaviate.

Toda la base vive detrás de la clase `BaseVectorial` (en `rag_modelos.py`), con cuatro métodos:
`reemplazar_todo`, `contar`, `listar` y `buscar_similares`. Para cambiar a una base real solo se reescribe
esa clase; la API y el resto de la lógica no cambian. Con pgvector, la búsqueda sería:

```sql
SELECT id, documento, texto, 1 - (vector <=> :pregunta) AS puntaje
FROM trozos ORDER BY vector <=> :pregunta LIMIT 3;
```

### Buenas prácticas que muestra

- **Separación por capas**: la API no sabe de vectores; la lógica no sabe de HTTP; las clases viven aparte.
- **Respuesta uniforme**: un solo sobre `{exito, mensaje, datos}` para éxitos y errores.
- **Contrato para la base de datos** e **inyección de dependencias** (`obtener_base` en `rag_api.py`): cambiar de base es cambiar una función.
- **Configuración por entorno** (`.env`): ni claves ni modelos dentro del código.
- **Secretos fuera de git**: `.env` está en `.gitignore`; las claves nunca se imprimen.
- **Errores propios** en la lógica (`ErrorProveedor`, `ErrorBaseVectorial`), que la API traduce a códigos HTTP con mensajes en español.
- **Esquemas de entrada y salida** con Pydantic: la API se valida y se documenta sola en Swagger (`/docs`).

### Cómo se vería en producción (microservicios)

En una empresa, estas piezas suelen separarse en servicios independientes:

| Pieza aquí | En producción |
|------------|---------------|
| `POST /index` | Un **servicio o tarea de indexación** que corre cuando cambian los documentos (por ejemplo, cada noche o al subir un archivo). |
| `POST /search`, `POST /chat` | El **servicio de consulta**: una API sin estado, con varias copias detrás de un balanceador. |
| `data/base_vectorial.json` | Una **base vectorial administrada** (pgvector, Azure AI Search). |
| Proveedores en `rag_logica.py` | **Modelos desplegados** en Azure AI Foundry (u otro proveedor), llamados por HTTP. |
| `.env` | Un **gestor de secretos** (Azure Key Vault) y variables de entorno del contenedor. |

Además se agregan autenticación, registros (logs), monitoreo, pruebas automáticas y despliegue
con contenedores (Docker). Este ejercicio deja todo eso fuera a propósito para que se vea el núcleo.

## Instalación

> **¿Primera vez o usas Windows?** Sigue la guía paso a paso: [INSTRUCCIONES.md](INSTRUCCIONES.md).

Necesitas Python 3.11 o 3.12.

```bash
cd mini-rag
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env        # Windows: copy .env.example .env
```

> En Linux, `sentence-transformers` instala PyTorch con soporte de GPU (~2 GB). Si no tienes GPU,
> instala antes la versión liviana: `pip install torch --index-url https://download.pytorch.org/whl/cpu`.

## Configuración: elige un modelo de chat

Los embeddings son locales por defecto (`EMBED_PROVIDER=local`): no necesitan clave y la primera
vez descargan un modelo de ~470 MB. Solo tienes que configurar el modelo de chat en `.env`.

**a) Azure AI Foundry**

```ini
CHAT_PROVIDER=azure
AZURE_OPENAI_ENDPOINT=https://TU-RECURSO.openai.azure.com/
AZURE_OPENAI_API_KEY=tu-clave
AZURE_OPENAI_API_VERSION=2024-10-21
AZURE_CHAT_DEPLOYMENT=gpt-4o-mini     # el NOMBRE DEL DESPLIEGUE, no el del modelo
```

Opcional, embeddings también en Azure (luego vuelve a indexar):
`EMBED_PROVIDER=azure` y `AZURE_EMBED_DEPLOYMENT=text-embedding-3-small`.

**b) Groq (gratis)** — crea una clave en https://console.groq.com/keys

```ini
CHAT_PROVIDER=openai_compat
OPENAI_BASE_URL=https://api.groq.com/openai/v1
OPENAI_API_KEY=gsk_...
CHAT_MODEL=llama-3.1-8b-instant
```

**c) Modelo local con LM Studio** — descarga un modelo, ve a *Developer* y pulsa *Start Server*

```ini
CHAT_PROVIDER=openai_compat
OPENAI_BASE_URL=http://localhost:1234/v1
OPENAI_API_KEY=
CHAT_MODEL=llama-3.2-3b-instruct      # el identificador que muestra LM Studio
```

Con Ollama es igual, con `OPENAI_BASE_URL=http://localhost:11434/v1` y `CHAT_MODEL=llama3.2`.

> Si cambias el `.env` con el servidor encendido, reinícialo.

## Cómo correrlo

```bash
uvicorn app.rag_api:app --reload
```

Luego abre en el navegador:

- **http://127.0.0.1:8000** — la página web: pulsa *Indexar documentos*, escribe una pregunta y
  usa *Buscar* (solo recuperación) o *Preguntar al modelo* (RAG completo). Puedes ver las fuentes
  con su puntaje, el prompt exacto enviado al modelo y el JSON que devolvió la API.
- **http://127.0.0.1:8000/visor** — el visor de documentos: la lista de documentos cargados,
  el texto original de cada uno y los trozos en que quedó guardado en la base vectorial.
  Es toda la información que el RAG puede consultar.
- **http://127.0.0.1:8000/docs** — Swagger: la documentación interactiva con todos los métodos,
  sus esquemas y el botón *Try it out* para probarlos.

| Método | Ruta | Qué devuelve en `datos` |
|--------|------|-------------------------|
| GET | `/health` | Proveedores activos y trozos indexados |
| POST | `/index` | Cantidad de trozos y dimensión de los vectores |
| GET | `/documents` | Cada documento con su texto completo y sus trozos indexados |
| POST | `/search` | `{"q": "...", "k": 3}` → umbral y los k trozos más parecidos con su puntaje |
| POST | `/chat` | `{"q": "...", "k": 3}` → respuesta, fuentes y prompt enviado |

Primero indexa. Si consultas antes, la API responde 409 con un mensaje claro.

## Tres preguntas de prueba

Pruébalas primero con *Buscar* (`/search`, solo recuperación) y luego con *Preguntar al modelo* (`/chat`, RAG completo).

| Pregunta | Qué observar |
|----------|--------------|
| **¿Cuántos días de vacaciones tengo al año?** (está en los documentos) | `/search` trae `vacaciones.txt` primero, con puntaje ~0.62, muy por encima de 0.30. `/chat` responde 15 días hábiles y cita `[vacaciones.txt]`. Mira `prompt_enviado`: el modelo solo recibió esos trozos. |
| **¿Cuál es la receta del ajiaco santafereño?** (no está) | `/search` igual devuelve 3 trozos (siempre devuelve k), pero todos con puntaje bajo (~0.18) y `supera_umbral: false`. `/chat` responde "No encuentro eso en los documentos" **sin llamar al modelo**: `prompt_enviado` es `null`. |
| **Va a nacer mi hijo, ¿cuánto tiempo me dan?** (parafraseada) | No comparte ninguna palabra con el documento (que dice "licencia de paternidad", "nacimiento") y aun así `licencias.txt` sale primero (~0.47). Los embeddings comparan **significado**, no palabras: una búsqueda por palabras clave no la encontraría. |

Para seguir experimentando: cambia `SCORE_MIN`, compara `k=1` con `k=5` o agrega tu propio
`.txt` en `data/docs` y vuelve a indexar.

## Errores frecuentes

- **"Falta la variable ... en el archivo .env"**: falta un valor en `.env`.
- **"No existe el modelo ... (404)"**: en Azure, `AZURE_CHAT_DEPLOYMENT` es el nombre que le diste al despliegue en Foundry.
- **"La clave de API fue rechazada (401)"**: la clave está mal copiada o es de otro recurso.
- **"No se pudo conectar"**: revisa la URL; si es local, que LM Studio u Ollama esté encendido.
- **"La base tiene vectores de N dimensiones..."**: cambiaste `EMBED_PROVIDER`; vuelve a indexar.
- **Windows: "la ejecución de scripts está deshabilitada"** al activar `.venv`: ejecuta una vez
  `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, o no actives el entorno y arranca con
  `.venv\Scripts\python -m uvicorn app.rag_api:app --reload`.
- **"No module named app"**: estás en otra carpeta; uvicorn se ejecuta desde la carpeta `mini-rag`.
- **Windows: cambias el código y no se aplica** (la consola dice *Reloading...* y se queda ahí):
  detén el servidor (Ctrl+C; si no responde, cierra la terminal) y vuelve a arrancarlo.
- **`/docs` responde `{"detail":"Not Found"}`** o uvicorn dice que la dirección está en uso: otro programa ocupa el puerto 8000. Usa otro puerto: `uvicorn app.rag_api:app --reload --port 8001` y abre http://127.0.0.1:8001/docs.
