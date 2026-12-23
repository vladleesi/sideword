"use strict";

// Optional conveniences. Without this script both install methods are listed one after the other
// and the start command can be selected as text.
(() => {
  function setUpCopy() {
    const button = document.querySelector("#copy-command");
    const status = document.querySelector("#copy-status");
    if (!button || !navigator.clipboard?.writeText) return;
    let reset = null;
    button.addEventListener("click", async () => {
      let copied = true;
      try { await navigator.clipboard.writeText(button.dataset.command); } catch { copied = false; }
      button.textContent = copied ? "Copied" : "Copy failed";
      status.textContent = copied ? "Command copied." : "The command could not be copied. Select it instead.";
      window.clearTimeout(reset);
      reset = window.setTimeout(() => { button.textContent = "Copy"; status.textContent = ""; }, 2500);
    });
    button.hidden = false;
  }

  function setUpTabs() {
    const list = document.querySelector("#install-tabs");
    if (!list) return;
    const tabs = ["docker", "python"].map(name => ({
      button: document.querySelector(`#tab-${name}`), panel: document.querySelector(`#panel-${name}`),
    }));
    const select = (index, moveFocus = false) => {
      tabs.forEach(({ button, panel }, position) => {
        const selected = position === index;
        button.setAttribute("aria-selected", String(selected));
        button.tabIndex = selected ? 0 : -1;
        panel.hidden = !selected;
      });
      if (moveFocus) tabs[index].button.focus();
    };
    tabs.forEach(({ button, panel }, index) => {
      panel.setAttribute("role", "tabpanel");
      button.addEventListener("click", () => select(index));
      button.addEventListener("keydown", event => {
        const next = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: tabs.length - 1 }[event.key];
        if (next === undefined) return;
        event.preventDefault();
        select((next + tabs.length) % tabs.length, true);
      });
    });
    list.hidden = false;
    select(0);
  }

  setUpCopy();
  setUpTabs();
})();
