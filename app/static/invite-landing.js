"use strict";

async function loadInviteStatus() {
  const find = selector => document.querySelector(selector);
  const token = new URLSearchParams(location.hash.slice(1)).get("invite");
  const message = find("#invite-status");
  find("#gate-host").textContent = location.host || "";
  // Status -> [label, explanation]. Only these fixed texts are shown, never server strings.
  const problems = {
    expired: ["Expired", "This link expired. Ask your administrator for a fresh invite."],
    closed: ["Closed", "This conversation is closed. Existing participants keep their saved history; new participants cannot join."],
    used: ["Sealed", "This room is sealed. All participant slots are filled."],
    revoked: ["Revoked", "This link was revoked by an administrator."],
    unknown: ["Unknown", "This invite token does not exist."],
    failed: ["Check failed", "Could not check this invite. Reload the page to try again."],
  };
  const finish = (state, label, heading) => {
    const panel = find("#invite-panel");
    panel.ariaBusy = "false";
    if (panel.dataset) panel.dataset.invite = state;
    find("#invite-label").textContent = label;
    find("#invite-heading").textContent = heading;
    find("#invite-skeleton").hidden = true;
  };
  const showProblem = status => {
    const known = Object.hasOwn(problems, status) ? status : "unknown";
    finish(known, `Invite · ${problems[known][0]}`,
      known === "failed" ? "This invite was not checked." : "This invite cannot be used.");
    message.textContent = problems[known][1];
    if (known !== "failed") return;
    const retry = find("#retry-invite");
    retry.hidden = false;
    retry.onclick = () => location.reload();
  };
  if (!/^[A-Za-z0-9_-]{20,128}$/.test(token || "")) {
    showProblem("unknown");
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
      finish("active", `Invite is active · ${personal ? "Personal chat" : "Group chat"}`,
        "You are invited to a private chat.");
      message.hidden = true;
      find("#active-invite").hidden = false;
      find("#invite-type").textContent = personal
        ? "This is a personal link for a private 1:1 chat. No account, no install."
        : "This is a group invite link. No account, no install.";
      find("#invite-password").hidden = !password_required;
      find("#invite-info").hidden = false;
      find("#invite-value").textContent = token;
    } else {
      showProblem(status);
    }
    const action = { active: "Continue in this browser", used: "Reconnect from your joined browser",
      closed: "Open saved conversation" }[status];
    if (typeof action === "string") {
      const link = find("#open-invite");
      link.href = "/client#invite=" + encodeURIComponent(token);
      link.textContent = action;
      link.hidden = false;
    }
  } catch {
    showProblem("failed");
  }
}

loadInviteStatus();
