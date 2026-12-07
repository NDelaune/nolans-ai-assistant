"use strict";
const byId = (id) => document.getElementById(id);
const user = byId("login-user"), password = byId("login-password"), confirmPassword = byId("login-confirm");
const button = byId("login-submit"), message = byId("login-status");
let state = null;
async function init() {
  try {
    const response = await fetch("/api/session",{cache:"no-store",mode:"same-origin"});
    if (!response.ok) throw new Error("Local login is unavailable. Check that the assistant is running and reload.");
    state = await response.json();
    if (state.unlocked) { location.reload(); return; }
    if (state.setup_required) {
      byId("login-title").textContent = "Create your workspace login";
      byId("login-explainer").textContent = "Choose a username and a passphrase of at least 15 characters. Existing saved work stays in place.";
      password.autocomplete = "new-password";
      password.minLength = 15;
      confirmPassword.required = true;
      byId("login-confirm-row").hidden = false;
      button.textContent = "Create login and unlock";
    }
    button.disabled = false;
  } catch (error) {
    message.textContent = error.message;
  }
}
byId("login-form").onsubmit = async (event) => {
  event.preventDefault();
  if (!state || button.disabled) return;
  if (state.setup_required && password.value !== confirmPassword.value) {
    message.textContent = "The passwords do not match.";
    return;
  }
  button.disabled = true;
  message.textContent = "Checking login.";
  try {
    const result = await fetch("/api/login/" + (state.setup_required ? "setup" : "unlock"),{
      mode:"same-origin",method:"POST",headers:{"Content-Type":"application/json","X-Local-Request":state.token},
      body:JSON.stringify({username:user.value,password:password.value}),
    });
    if (result.ok) {
      password.value = ""; confirmPassword.value = "";
      location.reload();
      return;
    }
    const reply = await result.json();
    message.textContent = reply.detail || "Could not unlock. Reload and try again.";
  } catch {
    message.textContent = "Could not reach the local app. Start it again, then reload.";
  }
  password.value = "";
  confirmPassword.value = "";
  button.disabled = false;
  password.focus();
};
void init();
