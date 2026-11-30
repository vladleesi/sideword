"use strict";

async function loadInviteStatus() {
  const token = new URLSearchParams(location.hash.slice(1)).get("invite");
  const message = document.querySelector("#invite-status");
  const statuses = {
    expired: "This link expired. Ask your administrator for a fresh invite.",
    closed: "This conversation is closed. Existing participants keep their saved history; new participants cannot join.",
    used: "This room is sealed. All participant slots are filled.",
    revoked: "This link was revoked by an administrator.",
    unknown: "This invite token does not exist.",
  };
  if (!/^[A-Za-z0-9_-]{20,128}$/.test(token || "")) {
    message.textContent = statuses.unknown;
    return;
  }
  try {
    const response = await fetch("/api/v1/links/status", {
      method: "POST", credentials: "omit", cache: "no-store",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token }),
    });
    if (!response.ok) throw new Error();
    const { status, personal, password_required } = await response.json();
    if (status === "active") {
      message.hidden = true;
      document.querySelector("#active-invite").hidden = false;
      document.querySelector("#invite-type").textContent = personal
        ? "This is a personal link for a private 1:1 chat." : "This is a group invite link.";
      document.querySelector("#invite-password").hidden = !password_required;
      document.querySelector("#invite-info").hidden = false;
      document.querySelector("#invite-value").textContent = token;
    } else {
      message.textContent = statuses[status] || statuses.unknown;
    }
    const action = { active: "Open web messenger", used: "Reconnect from your joined browser",
      closed: "Open saved conversation" }[status];
    if (typeof action === "string") {
      const link = document.querySelector("#open-invite");
      link.href = "/client#invite=" + encodeURIComponent(token);
      link.textContent = action;
      link.hidden = false;
    }
  } catch {
    message.textContent = "Could not check this invite. Reload the page to try again.";
  }
}

loadInviteStatus();
