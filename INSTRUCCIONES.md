# Cómo instalar y correr mini-rag (Windows)

Sigue los pasos en orden. Copia y pega cada comando en la terminal y espera a que termine
antes de pasar al siguiente.

> La primera vez toma unos 15 minutos y descarga cerca de 2 GB. Hazlo con buena conexión
> a internet, idealmente **antes** de la clase.

---

## Paso 0. Tener Python instalado (solo una vez)

1. Abre una terminal: tecla **Windows**, escribe `terminal` y pulsa Enter.
2. Escribe:
   ```
   python --version
   ```
3. Si dice `Python 3.11.x` o `Python 3.12.x`, ya lo tienes: pasa al paso 1.
4. Si dice otra cosa o da error, descarga **Python 3.12** desde https://www.python.org/downloads/windows/
   e instálalo. **Importante:** en la primera pantalla del instalador marca la casilla
   **"Add python.exe to PATH"**. Luego cierra la terminal y abre una nueva.

## Paso 1. Descargar el proyecto

En la página del repositorio en GitHub pulsa el botón verde **Code → Download ZIP**,
descomprímelo y entra a la carpeta **`mini-rag`** (donde está este archivo).

## Paso 2. Abrir una terminal en la carpeta del proyecto

En el Explorador de archivos, dentro de la carpeta `mini-rag`, haz **clic derecho en un espacio
vacío → "Abrir en Terminal"**.

> También puedes abrir la carpeta en VS Code y usar el menú **Terminal → Nueva terminal**.

## Paso 3. Crear el entorno virtual (solo una vez)

El entorno virtual (`.venv`) es una carpeta donde se instalan las librerías del proyecto, sin
tocar el resto de tu computador.

```
python -m venv .venv
```

## Paso 4. Activar el entorno virtual

```
.venv\Scripts\activate
```

Sabrás que funcionó porque la línea de la terminal empieza con **`(.venv)`**.

> **¿Error "la ejecución de scripts está deshabilitada"?** Ejecuta esto una sola vez y
> vuelve a intentar el comando de activar:
> ```
> Set-ExecutionPolicy -Scope CurrentUser RemoteSigned -Force
> ```

## Paso 5. Instalar las librerías (solo una vez)

```
pip install -r requirements.txt
```

Tarda varios minutos. Es normal ver muchas líneas de texto. Al final no debe aparecer
ningún mensaje en rojo con la palabra `ERROR`.

## Paso 6. Configurar el modelo de chat (solo una vez)

Crea tu archivo de configuración y ábrelo con el Bloc de notas:

```
copy .env.example .env
notepad .env
```

La forma más fácil y gratuita es **Groq**:

1. Crea una cuenta en https://console.groq.com y genera una clave en **API Keys**.
2. En el archivo `.env`, cambia estas líneas (deja el resto como está):
   ```
   CHAT_PROVIDER=openai_compat
   OPENAI_BASE_URL=https://api.groq.com/openai/v1
   OPENAI_API_KEY=pega-aqui-tu-clave
   CHAT_MODEL=llama-3.1-8b-instant
   ```
3. Guarda el archivo (Ctrl+S) y ciérralo.

> Si el profesor te entregó datos de Azure AI Foundry, usa en cambio `CHAT_PROVIDER=azure`
> y llena las líneas `AZURE_OPENAI_...`. Sin ninguna clave también puedes indexar, buscar y ver
> los documentos; solo "Preguntar al modelo" mostrará un aviso.
>
> **Nunca compartas tu archivo `.env`**: contiene tu clave.

## Paso 7. Arrancar el proyecto

```
uvicorn app.rag_api:app --reload
```

Cuando veas `Application startup complete`, abre en el navegador:

| Qué | Dirección |
|-----|-----------|
| La aplicación | http://127.0.0.1:8000 |
| Los documentos cargados | http://127.0.0.1:8000/visor |
| La API (Swagger) | http://127.0.0.1:8000/docs |

En la aplicación pulsa **"Indexar documentos"**. La primera vez descarga el modelo de
embeddings (~470 MB) y puede tardar un par de minutos. Después ya puedes hacer preguntas.

**Para detener el proyecto:** en la terminal pulsa **Ctrl+C**.

---

## Las siguientes veces

Solo necesitas 3 cosas: abrir la terminal en la carpeta `mini-rag` (paso 2), activar el entorno
y arrancar:

```
.venv\Scripts\activate
uvicorn app.rag_api:app --reload
```

---

## Si algo falla

| Mensaje o síntoma | Solución |
|-------------------|----------|
| `python` no se reconoce como comando | Python no está instalado o no se marcó "Add python.exe to PATH". Reinstálalo (paso 0) o usa `py -m venv .venv` en el paso 3. |
| La ejecución de scripts está deshabilitada | Ejecuta `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned -Force` (paso 4). |
| `uvicorn` no se reconoce como comando | El entorno no está activado: la línea no empieza con `(.venv)`. Repite el paso 4. |
| `No module named app` | La terminal no está en la carpeta `mini-rag`. Repite el paso 2. |
| La dirección ya está en uso / `/docs` muestra `{"detail":"Not Found"}` | Otro programa usa el puerto 8000. Arranca con `uvicorn app.rag_api:app --reload --port 8001` y usa `8001` en las direcciones. |
| "Falta la variable ... en el archivo .env" | No creaste el `.env` o falta un valor (paso 6). Después de cambiarlo, detén (Ctrl+C) y vuelve a arrancar. |
| "La clave de API fue rechazada (401)" | La clave está mal copiada. Revísala en `.env` (sin espacios ni comillas). |
| Cambias el código y no se aplica | Detén con Ctrl+C (si no responde, cierra la terminal) y vuelve a arrancar. |

---

## ¿Usas macOS o Linux?

Los pasos son iguales, con estas diferencias:

```bash
python3 -m venv .venv          # paso 3
source .venv/bin/activate      # paso 4
cp .env.example .env           # paso 6 (edítalo con cualquier editor)
```
