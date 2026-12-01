// Funciones compartidas por las páginas de mini-rag.

const $ = (id) => document.getElementById(id);

// Escapa texto antes de meterlo en el HTML (evita que un documento "rompa" la página).
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// Una sola función para hablar con la API. Como TODOS los endpoints devuelven el mismo
// sobre {exito, mensaje, datos}, el manejo es siempre igual.
async function llamarApi(metodo, ruta, cuerpo) {
  const r = await fetch(ruta, {
    method: metodo,
    headers: { "Content-Type": "application/json" },
    body: cuerpo ? JSON.stringify(cuerpo) : undefined,
  });
  const sobre = await r.json();
  if (!sobre.exito) throw new Error(sobre.mensaje);
  return sobre;
}
