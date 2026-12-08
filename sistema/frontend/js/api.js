// Pedidos à API. Toda tela usa api("/rota", {filtro: valor}); os filtros vazios não vão na URL.
export async function api(rota, params = {}) {
  const url = new URL(rota, location.origin);
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, v);
  }
  const resp = await fetch(url);
  if (!resp.ok) {
    let msg = `${resp.status}`;
    try { msg = (await resp.json()).detail || msg; } catch { /* resposta sem JSON */ }
    throw new Error(msg);
  }
  return resp.json();
}

export function urlApi(rota, params = {}) {
  const url = new URL(rota, location.origin);
  for (const [k, v] of Object.entries(params)) if (v) url.searchParams.set(k, v);
  return url.toString();
}
