"use strict";
document.addEventListener("DOMContentLoaded", async () => {
  const form = document.getElementById("owner-login");
  const message = document.getElementById("login-message");
  const button = form.querySelector("button");
  const tokenRow = document.getElementById("enrollment-row");
  const token = form.elements.enrollment_token;

  function decode(value) {
    const text = value.replaceAll("-", "+").replaceAll("_", "/");
    return Uint8Array.from(atob(text + "=".repeat((4 - text.length % 4) % 4)), c => c.charCodeAt(0));
  }
  function encode(buffer) {
    const bytes = new Uint8Array(buffer);
    let value = "";
    for (const byte of bytes) value += String.fromCharCode(byte);
    return btoa(value).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
  }
  async function post(path, data) {
    const response = await fetch(path, {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Access denied");
    return result;
  }
  let mode;
  button.disabled = true;
  try {
    const response = await fetch("/api/auth/mode", {cache: "no-store"});
    if (!response.ok) throw new Error("Owner access is unavailable");
    mode = await response.json();
    tokenRow.hidden = !mode.enrollment_required;
    token.required = !!mode.enrollment_required;
    if (mode.passkey_required && (!window.isSecureContext || !window.PublicKeyCredential))
      throw new Error("Use a passkey-capable browser over the private HTTPS site.");
    button.disabled = false;
  } catch (error) {
    message.textContent = error.message;
    return;
  }
  form.addEventListener("submit", async event => {
    event.preventDefault();
    button.disabled = true;
    message.textContent = "Checking access…";
    try {
      const payload = {secret: form.elements.secret.value};
      if (mode.enrollment_required) payload.enrollment_token = token.value;
      let result = await post("/api/auth/login", payload);
      form.elements.secret.value = "";
      token.value = "";
      if (mode.passkey_required) {
        if (!result.options || !result.flow) throw new Error("Passkey request missing");
        const options = result.options;
        options.challenge = decode(options.challenge);
        let credential;
        if (result.passkey === "enroll") {
          options.user.id = decode(options.user.id);
          (options.excludeCredentials || []).forEach(c => { c.id = decode(c.id); });
          message.textContent = "Enroll your device passkey.";
          credential = await navigator.credentials.create({publicKey: options});
        } else if (result.passkey === "authenticate") {
          (options.allowCredentials || []).forEach(c => { c.id = decode(c.id); });
          message.textContent = "Verify yourself on your device.";
          credential = await navigator.credentials.get({publicKey: options});
        } else throw new Error("Unsupported passkey request");
        if (!credential) throw new Error("Passkey operation cancelled");
        const raw = credential.response;
        const body = {
          id: credential.id, rawId: encode(credential.rawId), type: credential.type,
          response: {clientDataJSON: encode(raw.clientDataJSON)},
          clientExtensionResults: credential.getClientExtensionResults(),
        };
        if (result.passkey === "enroll") {
          body.response.attestationObject = encode(raw.attestationObject);
          if (raw.getTransports) body.response.transports = raw.getTransports();
        } else {
          body.response.authenticatorData = encode(raw.authenticatorData);
          body.response.signature = encode(raw.signature);
          body.response.userHandle = raw.userHandle ? encode(raw.userHandle) : null;
        }
        result = await post("/api/auth/passkey", {flow: result.flow, credential: body});
      }
      if (!result.authenticated) throw new Error("Access denied");
      location.replace(mode.passkey_required ? "/admin" : "/");
    } catch (error) {
      message.textContent = error.message || "Verification failed.";
      form.elements.secret.value = "";
      token.value = "";
      form.elements.secret.focus();
      button.disabled = false;
    }
  });
});
