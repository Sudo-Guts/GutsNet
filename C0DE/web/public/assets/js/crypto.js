"use strict";

const byId = (id) => document.getElementById(id);
const show = (id, value) => { byId(id).textContent = value === undefined || value === null || value === "" ? "—" : value; };
const labels = {
  connecting: "Conectando", receiving: "Recibiendo", waiting_echo: "Esperando Echo",
  waiting_owner: "Listo para retornar", returning_echo: "Retornando Echo",
  echo_sent: "Echo retornado", echo_received: "Echo recibido",
  invalid_request: "Solicitud inválida", invalid_destination: "IP o puerto inválidos",
  destination_not_allowed: "Destino fuera de la LAN permitida",
  unsupported_algorithm: "Algoritmo no disponible", invalid_message: "Mensaje fuera del límite de 1 a 4096 bytes UTF-8",
  echo_not_pending: "La conexión ya no está pendiente", busy: "Límite de transmisiones alcanzado",
  invalid_hex: "Línea hexadecimal inválida", premature_eof: "Conexión cerrada antes del LF",
  message_too_large: "Trama fuera del límite", timeout: "Tiempo de espera agotado",
  decrypt_failed: "Falló la operación de descifrado local", encrypt_failed: "Falló el cifrado local",
  auth_failed: "Falló la autenticación de la trama", tcp_error: "Error TCP",
  connection_refused: "Conexión rechazada por el destino",
};
let ws;
let authorized = false;
let revision = -1;
let snapshot = {history: [], pending: []};
let poll;

function notice(message, isError = false) {
  show("notice", message);
  byId("notice").dataset.error = String(isError);
}

function send(message) {
  if (authorized && ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify(message));
}

function refresh() {
  send({type: "state", since: revision});
}

function status(record) {
  if (!record) return "—";
  return labels[record.error || record.status] || record.status;
}

function decoded(record) {
  const data = record?.recovered;
  if (!data) return null;
  return data.decode_status === "invalid_utf8" ? "UTF-8 inválido · ver hexadecimal" : data.text;
}

function render() {
  const history = snapshot.history;
  const tx = history.find((item) => item.direction === "TX");
  const pending = byId("pending");
  const previous = pending.value;
  pending.replaceChildren();
  for (const item of snapshot.pending) {
    const option = new Option(`#${item.id} · ${item.origin}`, String(item.id));
    pending.add(option);
  }
  if (!pending.options.length) pending.add(new Option("Sin conexiones pendientes", ""));
  if ([...pending.options].some((item) => item.value === previous)) pending.value = previous;
  pending.disabled = !snapshot.pending.length;
  byId("return-echo").disabled = !pending.value;
  const rx = snapshot.pending.find((item) => String(item.id) === pending.value)
    || history.find((item) => item.direction === "RX");
  const returned = history.find((item) => item.direction === "RX" && item.echo_ciphertext);
  show("listen", snapshot.listen);
  show("tx-original", tx?.original?.text);
  show("tx-hex", tx?.ciphertext);
  show("rx-origin", rx?.origin);
  show("rx-hex", rx?.ciphertext);
  show("rx-text", decoded(rx));
  show("rx-plain-hex", rx?.recovered?.hex);
  show("rx-status", status(rx));
  show("echo-returned", returned?.echo_ciphertext);
  show("echo-received", tx?.echo_ciphertext);
  show("echo-text", decoded(tx));
  show("echo-hex", tx?.recovered?.hex);
  let echoStatus = status(tx);
  if (tx?.matches_original === true) echoStatus += " · coincide con el original";
  if (tx?.matches_original === false) echoStatus += " · diferente del original";
  if (returned) echoStatus += ` · RX #${returned.id} retornado`;
  show("echo-status", echoStatus);

  byId("history").replaceChildren(...history.map((record) => {
    const row = document.createElement("tr");
    const values = [new Date(record.date).toLocaleString("es-MX"), record.direction,
      record.origin, record.destination, record.algorithm,
      [status(record), decoded(record)].filter(Boolean).join(" · ")];
    for (const value of values) {
      const cell = row.insertCell();
      cell.textContent = value || "—";
    }
    return row;
  }));
}

byId("login").addEventListener("submit", (event) => {
  event.preventDefault();
  if (location.protocol !== "https:") {
    notice("Abre esta página por HTTPS para iniciar sesión.", true);
    return;
  }
  if (ws && ws.readyState < WebSocket.CLOSING) return;
  revision = -1;
  const token = byId("token").value;
  byId("token").value = "";
  const socket = new WebSocket(`wss://${location.host}/ws-crypto`);
  ws = socket;
  socket.addEventListener("open", () => {
    socket.send(JSON.stringify({type: "auth", token}));
  }, {once: true});
  socket.addEventListener("message", ({data}) => {
    if (socket !== ws) return;
    const payload = JSON.parse(data);
    if (payload.type === "welcome") {
      authorized = true;
      show("connection", "Propietario conectado");
      byId("controls").hidden = false;
      byId("login").hidden = true;
      byId("tx").querySelector("button").disabled = !payload.algorithms.includes("xor");
      notice("Comunicación TCP disponible.");
      refresh();
      poll = setInterval(refresh, 750);
    } else if (payload.type === "state") {
      revision = payload.revision;
      snapshot = payload;
      render();
    } else if (payload.type === "accepted") {
      refresh();
    } else if (payload.type === "error") {
      notice(labels[payload.code] || payload.code, true);
      refresh();
    } else if (payload.type === "csv") {
      const url = URL.createObjectURL(new Blob(["\uFEFF", payload.content], {type: "text/csv;charset=utf-8"}));
      const link = document.createElement("a");
      link.href = url;
      link.download = "gutsnet-crypto-evidencias.csv";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
  });
  socket.addEventListener("close", ({code}) => {
    if (socket !== ws) return;
    authorized = false;
    clearInterval(poll);
    snapshot = {history: [], pending: []};
    byId("message").value = "";
    byId("token").value = "";
    render();
    byId("controls").hidden = true;
    byId("login").hidden = false;
    show("connection", "Sesión cerrada");
    notice(code === 1008 ? "Token rechazado por el servidor." : "Conexión WebSocket cerrada.", true);
  });
});

byId("tx").addEventListener("submit", (event) => {
  event.preventDefault();
  send({type: "tx", ip: byId("ip").value.trim(), port: Number(byId("port").value),
    algorithm: byId("algorithm").value, message: byId("message").value});
});
byId("pending").addEventListener("change", render);
byId("return-echo").addEventListener("click", () => {
  const id = Number(byId("pending").value);
  if (id) send({type: "echo", id});
});
byId("csv").addEventListener("click", () => send({type: "csv"}));
