"use strict";

// The app works without this file. It adds saving while you type and local times.

function showLocalTimes(root) {
  const today = new Date().toDateString();
  for (const el of root.querySelectorAll("time")) {
    const date = new Date(el.dateTime);
    el.textContent = date.toDateString() === today
      ? date.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })
      : date.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
    el.title = date.toLocaleString("en-GB");
  }
}

function startEditor(form) {
  const SAVE_AFTER = 800;
  const field = form.elements;
  const status = document.querySelector("[data-status]");
  const deletion = document.querySelector(".delete");

  let saved = read();     // what the server has
  let pending = null;     // sent, but not confirmed yet
  let running = null;     // the save in progress
  let timer = null;
  let failures = 0;
  let stopped = false;    // saving again cannot succeed on this page

  function read() {
    return { title: field.title.value, body: field.body.value };
  }

  function same(a, b) {
    return a.title === b.title && a.body === b.body;
  }

  function isBlank(text) {
    return !text.title.trim() && !text.body.trim();
  }

  function hasUnsavedText() {
    const now = read();
    if (pending) return true;
    return !same(saved, now) && !(field.revision.value === "0" && isBlank(now));
  }

  function show(text, isError = false) {
    status.textContent = text;
    status.classList.toggle("error", isError);
  }

  async function send(text) {
    const data = new URLSearchParams(new FormData(form));
    data.set("title", text.title);
    data.set("body", text.body);
    const response = await fetch(form.getAttribute("action"), {
      method: "POST",
      body: data,
      headers: { Accept: "application/json" },
      signal: AbortSignal.timeout(15000),
    });
    const reply = await response.json().catch(() => ({}));
    return { status: response.status, reply };
  }

  function accept(reply) {
    if (field.revision.value === "0") {
      const id = field.id.value;
      form.action = `/notes/${id}`;
      history.replaceState(null, "", `/notes/${id}`);
      document.body.dataset.view = "note";
      deletion.hidden = false;
      document.querySelector("[data-empty]")?.remove();
      document.querySelector("nav a[aria-current]")?.removeAttribute("aria-current");
    }
    field.revision.value = reply.revision;

    const list = document.querySelector("nav ul");
    const template = document.createElement("template");
    template.innerHTML = reply.item; // Rendered and escaped by the server.
    showLocalTimes(template.content);
    const old = list.querySelector(`[data-note="${field.id.value}"]`);
    const hadFocus = old?.contains(document.activeElement);
    old?.remove();
    list.prepend(template.content);
    if (hadFocus) list.querySelector("a").focus();
  }

  // Saves until the server has what is on the screen. Resolves to true if it does.
  // After a lost reply the same text is sent again first: the server recognises a repeat,
  // while newer text on top of an unconfirmed save would look like a conflict.
  async function saveAll() {
    clearTimeout(timer);
    while (!stopped && hasUnsavedText()) {
      pending ??= read();
      if (!failures) show("Saving…");
      let result;
      try {
        result = await send(pending);
      } catch {
        result = { status: 0, reply: {} };
      }
      if (result.status === 200) {
        accept(result.reply);
        saved = pending;
        pending = null;
        failures = 0;
        const time = new Date().toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
        show(`Saved ${time}`);
      } else if (result.status === 0 || result.status >= 500) {
        failures += 1;
        show("Not saved yet. The server isn’t answering. Trying again…", true);
        timer = setTimeout(save, Math.min(1000 * 2 ** failures, 10000));
        return false;
      } else if (result.status === 413 || result.status === 422) {
        pending = null; // Fixed by editing, which saves again.
        show(result.reply.error || "The note is too long. Shorten it to save.", true);
        return false;
      } else {
        stopped = true;
        show(result.status === 404
          ? "This note was deleted in another window. Copy your text into a new note."
          : result.reply.error || "Not saved. Copy your text, then reload the page.", true);
        return false;
      }
    }
    return !stopped;
  }

  function save() {
    running ??= saveAll().finally(() => { running = null; });
    return running;
  }

  form.addEventListener("input", () => {
    if (stopped || failures) return;
    clearTimeout(timer);
    if (hasUnsavedText()) {
      show("");
      timer = setTimeout(save, SAVE_AFTER);
    }
  });

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    save();
  });

  field.title.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.isComposing) {
      event.preventDefault();
      field.body.focus();
    }
  });

  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
      event.preventDefault();
      save();
    }
  });

  window.addEventListener("online", () => { if (failures) save(); });

  // Links and forms that leave the note wait until it is saved. If saving is failing, the
  // browser asks instead, so nobody is locked into the page.
  let leaving = false;
  async function leave(event, go) {
    if (leaving || event.defaultPrevented || !hasUnsavedText()) return;
    if (status.classList.contains("error")) return;
    event.preventDefault();
    if (await save() && !hasUnsavedText()) {
      leaving = true;
      go();
    }
  }

  document.addEventListener("click", (event) => {
    const link = event.target.closest("a[href^='/']");
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return;
    leave(event, () => { location.href = link.href; });
  });

  for (const other of document.querySelectorAll("[data-leave]")) {
    other.addEventListener("submit", (event) => leave(event, () => other.submit()));
  }

  document.querySelector("[data-delete]").addEventListener("submit", () => {
    leaving = true;
    stopped = true;
    clearTimeout(timer);
  });

  document.querySelector("[data-keep]").addEventListener("click", () => {
    deletion.open = false;
    deletion.querySelector("summary").focus();
  });

  deletion.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      deletion.open = false;
      deletion.querySelector("summary").focus();
    }
  });

  window.addEventListener("beforeunload", (event) => {
    if (!leaving && hasUnsavedText()) event.preventDefault();
  });
}

showLocalTimes(document);

const editor = document.querySelector("[data-editor]");
if (editor) startEditor(editor);

// A second click must not sign up or log in twice.
for (const form of document.querySelectorAll("[data-once]")) {
  form.addEventListener("submit", () => {
    form.querySelector("button").disabled = true;
  });
}
window.addEventListener("pageshow", () => {
  for (const button of document.querySelectorAll("[data-once] button")) button.disabled = false;
});
