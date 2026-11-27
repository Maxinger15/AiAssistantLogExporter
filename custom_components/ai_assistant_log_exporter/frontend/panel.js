// AI Assistant Log Exporter panel. Plain web component, no build step.
const DOMAIN = "ai_assistant_log_exporter";
const EXPORT_PATH = "/api/ai_assistant_log_exporter/export";

const TEXT = {
  en: {
    title: "AI Assistant Logs",
    intro:
      "Your recorded Assist requests, pseudonymized. Check them, delete what you don't want to share, then download the file and send it.",
    recording: "Recording",
    on: "on",
    off: "paused",
    pause: "Pause",
    resume: "Resume",
    settings: "Settings",
    profile: "Profile",
    anonymization: "Pseudonymization",
    download: "Download",
    deleteSelected: "Delete selected",
    clearAll: "Delete all",
    confirmClear: "Really delete all entries? This cannot be undone.",
    confirmDelete: (n) => `Delete ${n} entries?`,
    search: "Search",
    moreFilters: "More filters",
    lessFilters: "Fewer filters",
    all: "All",
    agent: "Assistant",
    local: "Home Assistant",
    llm: "AI model",
    result: "Result",
    success: "Success",
    error: "Error",
    area: "Area",
    retriesOnly: "Only repeated requests",
    day: "Day",
    category: "Category",
    request: "Request",
    action: "Action",
    none: "No entries.",
    shown: (n, t) => `${n} of ${t} entries`,
    dlTitle: "Before you share",
    dlText:
      "The file contains your recorded requests in pseudonymized form (names of people, places and devices are replaced). When you send it, it is used to train and evaluate AI models for smart home assistants and may be published as part of a dataset. Please make sure the other people in your household are fine with that.",
    dlConfirm: "I have checked the entries and agree",
    cancel: "Cancel",
    retry: "repeated",
    profiles: {
      balanced: "Balanced",
      smart_home: "Smart home only",
      share_all: "Everything",
      custom: "Custom",
    },
    modes: { standard: "Standard", strict: "Strict" },
    categories: {
      device_control: "Device control",
      state_query: "Status",
      timer_time: "Timer & time",
      media: "Media",
      weather: "Weather",
      scripts_automations: "Scripts",
      lists_todos: "Lists",
      calendar: "Calendar",
      free_chat: "Free conversation",
      not_understood: "Not understood",
    },
  },
  de: {
    title: "AI-Assistent Logs",
    intro:
      "Deine aufgezeichneten Assist-Anfragen, pseudonymisiert. Prüfe sie, lösche, was du nicht teilen möchtest, lade dann die Datei herunter und schicke sie.",
    recording: "Aufzeichnung",
    on: "aktiv",
    off: "pausiert",
    pause: "Pausieren",
    resume: "Fortsetzen",
    settings: "Einstellungen",
    profile: "Profil",
    anonymization: "Pseudonymisierung",
    download: "Herunterladen",
    deleteSelected: "Auswahl löschen",
    clearAll: "Alle löschen",
    confirmClear: "Wirklich alle Einträge löschen? Das kann nicht rückgängig gemacht werden.",
    confirmDelete: (n) => `${n} Einträge löschen?`,
    search: "Suchen",
    moreFilters: "Mehr Filter",
    lessFilters: "Weniger Filter",
    all: "Alle",
    agent: "Assistent",
    local: "Home Assistant",
    llm: "KI-Modell",
    result: "Ergebnis",
    success: "Erfolg",
    error: "Fehler",
    area: "Bereich",
    retriesOnly: "Nur wiederholte Anfragen",
    day: "Tag",
    category: "Kategorie",
    request: "Anfrage",
    action: "Aktion",
    none: "Keine Einträge.",
    shown: (n, t) => `${n} von ${t} Einträgen`,
    dlTitle: "Bevor du die Datei teilst",
    dlText:
      "Die Datei enthält deine aufgezeichneten Anfragen in pseudonymisierter Form (Namen von Personen, Orten und Geräten sind ersetzt). Wenn du sie schickst, wird sie zum Trainieren und Testen von KI-Modellen für Smart-Home-Assistenten verwendet und kann Teil eines veröffentlichten Datensatzes werden. Bitte stelle sicher, dass die anderen Personen in deinem Haushalt damit einverstanden sind.",
    dlConfirm: "Ich habe die Einträge geprüft und bin einverstanden",
    cancel: "Abbrechen",
    retry: "wiederholt",
    profiles: {
      balanced: "Ausgewogen",
      smart_home: "Nur Smart Home",
      share_all: "Alles",
      custom: "Benutzerdefiniert",
    },
    modes: { standard: "Standard", strict: "Strikt" },
    categories: {
      device_control: "Gerätesteuerung",
      state_query: "Status",
      timer_time: "Timer & Uhrzeit",
      media: "Medien",
      weather: "Wetter",
      scripts_automations: "Skripte",
      lists_todos: "Listen",
      calendar: "Kalender",
      free_chat: "Freie Unterhaltung",
      not_understood: "Nicht verstanden",
    },
  },
};

const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

class AiAssistantLogPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._data = null;
    this._selected = new Set();
    this._filters = { categories: new Set(), search: "", agent: "all", result: "all", area: "", retries: false };
    this._showMore = false;
    this._dialog = false;
    this._loaded = false;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._loaded) {
      this._loaded = true;
      this._load();
    }
  }

  get t() {
    const lang = (this._hass?.language || "en").split("-")[0];
    return TEXT[lang] || TEXT.en;
  }

  async _load() {
    try {
      this._data = await this._hass.callWS({ type: `${DOMAIN}/list` });
      this._error = null;
    } catch (err) {
      this._error = err.message || String(err);
    }
    this._render();
  }

  _filtered() {
    const f = this._filters;
    const search = f.search.trim().toLowerCase();
    return (this._data?.records || [])
      .filter((r) => {
        if (f.categories.size && !f.categories.has(r.category)) return false;
        if (search && !JSON.stringify([r.utterance, r.tool_calls]).toLowerCase().includes(search)) return false;
        if (f.agent === "local" && r.handled_by !== "local_intent") return false;
        if (f.agent === "llm" && r.handled_by !== "llm") return false;
        if (f.result === "success" && r.result === "error") return false;
        if (f.result === "error" && r.result !== "error") return false;
        if (f.area && !(r.spans || []).some((s) => s.type === "area" && s.value.toLowerCase() === f.area)) return false;
        if (f.retries && !r.retry_within_30s) return false;
        return true;
      })
      .reverse();
  }

  _highlight(record) {
    const text = record.utterance || "";
    let out = "";
    let pos = 0;
    for (const span of record.spans || []) {
      out += esc(text.slice(pos, span.start));
      out += `<mark class="${span.generic ? "generic" : ""}" title="${esc(span.type)}">${esc(text.slice(span.start, span.end))}</mark>`;
      pos = span.end;
    }
    return out + esc(text.slice(pos));
  }

  async _delete(ids) {
    if (!ids.length || !confirm(this.t.confirmDelete(ids.length))) return;
    await this._hass.callWS({ type: `${DOMAIN}/delete`, ids });
    ids.forEach((id) => this._selected.delete(id));
    await this._load();
  }

  async _clear() {
    if (!confirm(this.t.confirmClear)) return;
    await this._hass.callWS({ type: `${DOMAIN}/clear` });
    this._selected.clear();
    await this._load();
  }

  async _toggleRecording() {
    await this._hass.callWS({ type: `${DOMAIN}/set_recording`, enabled: !this._data.recording });
    await this._load();
  }

  async _download() {
    const result = await this._hass.callWS({ type: "auth/sign_path", path: EXPORT_PATH, expires: 60 });
    const link = document.createElement("a");
    link.href = result.path;
    link.download = "";
    document.body.appendChild(link);
    link.click();
    link.remove();
    this._dialog = false;
    this._render();
  }

  _render() {
    const t = this.t;
    const root = this.shadowRoot;
    if (this._error) {
      root.innerHTML = `<style>${STYLE}</style><div class="page"><p class="error">${esc(this._error)}</p></div>`;
      return;
    }
    if (!this._data) {
      root.innerHTML = `<style>${STYLE}</style><div class="page"><p>…</p></div>`;
      return;
    }
    const records = this._data.records;
    const rows = this._filtered();
    const counts = {};
    records.forEach((r) => (counts[r.category] = (counts[r.category] || 0) + 1));
    const areas = [...new Set(records.flatMap((r) => (r.spans || []).filter((s) => s.type === "area").map((s) => s.value.toLowerCase())))].sort();
    const f = this._filters;

    root.innerHTML = `
      <style>${STYLE}</style>
      <div class="page">
        <header>
          <h1>${esc(t.title)}</h1>
          <p class="intro">${esc(t.intro)}</p>
          <div class="status">
            <span class="badge ${this._data.recording ? "on" : "off"}">${esc(t.recording)}: ${esc(this._data.recording ? t.on : t.off)}</span>
            <span>${esc(t.profile)}: <b>${esc(t.profiles[this._data.profile] || this._data.profile)}</b></span>
            <span>${esc(t.anonymization)}: <b>${esc(t.modes[this._data.anonymization] || this._data.anonymization)}</b></span>
          </div>
          <div class="actions">
            <button id="download" class="primary" ${records.length ? "" : "disabled"}>${esc(t.download)}</button>
            <button id="toggle">${esc(this._data.recording ? t.pause : t.resume)}</button>
            <a class="button" href="/config/integrations/integration/${DOMAIN}">${esc(t.settings)}</a>
            <span class="spacer"></span>
            <button id="delete-selected" ${this._selected.size ? "" : "disabled"}>${esc(t.deleteSelected)} (${this._selected.size})</button>
            <button id="clear" class="danger" ${records.length ? "" : "disabled"}>${esc(t.clearAll)}</button>
          </div>
        </header>

        <div class="filters">
          <div class="chips">
            <button class="chip ${f.categories.size ? "" : "active"}" data-cat="">${esc(t.all)} (${records.length})</button>
            ${Object.keys(t.categories)
              .filter((c) => counts[c])
              .map((c) => `<button class="chip ${f.categories.has(c) ? "active" : ""}" data-cat="${c}">${esc(t.categories[c])} (${counts[c]})</button>`)
              .join("")}
          </div>
          <div class="row">
            <input id="search" type="search" placeholder="${esc(t.search)}" value="${esc(f.search)}">
            <button id="more" class="link">${esc(this._showMore ? t.lessFilters : t.moreFilters)}</button>
          </div>
          ${
            this._showMore
              ? `<div class="row more">
                  <label>${esc(t.agent)} <select id="agent">
                    ${["all", "local", "llm"].map((v) => `<option value="${v}" ${f.agent === v ? "selected" : ""}>${esc(v === "all" ? t.all : t[v])}</option>`).join("")}
                  </select></label>
                  <label>${esc(t.result)} <select id="result">
                    ${["all", "success", "error"].map((v) => `<option value="${v}" ${f.result === v ? "selected" : ""}>${esc(v === "all" ? t.all : t[v])}</option>`).join("")}
                  </select></label>
                  <label>${esc(t.area)} <select id="area">
                    <option value="">${esc(t.all)}</option>
                    ${areas.map((a) => `<option value="${esc(a)}" ${f.area === a ? "selected" : ""}>${esc(a)}</option>`).join("")}
                  </select></label>
                  <label><input id="retries" type="checkbox" ${f.retries ? "checked" : ""}> ${esc(t.retriesOnly)}</label>
                </div>`
              : ""
          }
        </div>

        <p class="count">${esc(t.shown(rows.length, records.length))}</p>
        ${
          rows.length
            ? `<table>
                <thead><tr>
                  <th><input type="checkbox" id="select-all" ${rows.length && rows.every((r) => this._selected.has(r.id)) ? "checked" : ""}></th>
                  <th>${esc(t.day)}</th><th>${esc(t.category)}</th><th>${esc(t.request)}</th><th>${esc(t.action)}</th>
                  <th>${esc(t.result)}</th><th>${esc(t.agent)}</th><th></th>
                </tr></thead>
                <tbody>
                  ${rows
                    .map(
                      (r) => `<tr>
                        <td><input type="checkbox" class="sel" data-id="${esc(r.id)}" ${this._selected.has(r.id) ? "checked" : ""}></td>
                        <td class="nowrap">${esc(r._day || "")}<br><small>${esc(r.time_bucket)}</small></td>
                        <td>${esc(t.categories[r.category] || r.category)}</td>
                        <td>${this._highlight(r)}${r.retry_within_30s ? ` <small class="retry">${esc(t.retry)}</small>` : ""}</td>
                        <td><code>${(r.tool_calls || []).map((c) => `${esc(c.name)}(${esc(JSON.stringify(c.args))})`).join("<br>")}</code></td>
                        <td class="${r.result === "error" ? "err" : ""}">${esc(r.result)}${r.error_code ? `<br><small>${esc(r.error_code)}</small>` : ""}</td>
                        <td>${esc(r.handled_by === "local_intent" ? t.local : r.handled_by === "llm" ? t.llm : r.handled_by)}<br><small>${esc(r.agent_type || "")}</small></td>
                        <td><button class="icon" data-delete="${esc(r.id)}" title="${esc(t.deleteSelected)}">✕</button></td>
                      </tr>`
                    )
                    .join("")}
                </tbody>
              </table>`
            : `<p class="empty">${esc(t.none)}</p>`
        }
      </div>
      ${
        this._dialog
          ? `<div class="backdrop"><div class="dialog">
              <h2>${esc(t.dlTitle)}</h2>
              <p>${esc(t.dlText)}</p>
              <label><input type="checkbox" id="dl-ok"> ${esc(t.dlConfirm)}</label>
              <div class="actions">
                <button id="dl-cancel">${esc(t.cancel)}</button>
                <button id="dl-go" class="primary" disabled>${esc(t.download)}</button>
              </div>
            </div></div>`
          : ""
      }
    `;
    this._bind(rows);
  }

  _bind(rows) {
    const $ = (sel) => this.shadowRoot.querySelector(sel);
    const on = (sel, ev, fn) => $(sel)?.addEventListener(ev, fn);
    on("#download", "click", () => ((this._dialog = true), this._render()));
    on("#toggle", "click", () => this._toggleRecording());
    on("#clear", "click", () => this._clear());
    on("#delete-selected", "click", () => this._delete([...this._selected]));
    on("#more", "click", () => ((this._showMore = !this._showMore), this._render()));
    on("#search", "input", (e) => {
      this._filters.search = e.target.value;
      this._render();
      const input = $("#search");
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
    });
    for (const key of ["agent", "result", "area"]) {
      on(`#${key}`, "change", (e) => ((this._filters[key] = e.target.value), this._render()));
    }
    on("#retries", "change", (e) => ((this._filters.retries = e.target.checked), this._render()));
    this.shadowRoot.querySelectorAll(".chip").forEach((chip) =>
      chip.addEventListener("click", () => {
        const cat = chip.dataset.cat;
        if (!cat) this._filters.categories.clear();
        else if (this._filters.categories.has(cat)) this._filters.categories.delete(cat);
        else this._filters.categories.add(cat);
        this._render();
      })
    );
    this.shadowRoot.querySelectorAll(".sel").forEach((box) =>
      box.addEventListener("change", () => {
        box.checked ? this._selected.add(box.dataset.id) : this._selected.delete(box.dataset.id);
        this._render();
      })
    );
    on("#select-all", "change", (e) => {
      rows.forEach((r) => (e.target.checked ? this._selected.add(r.id) : this._selected.delete(r.id)));
      this._render();
    });
    this.shadowRoot.querySelectorAll("[data-delete]").forEach((btn) =>
      btn.addEventListener("click", () => this._delete([btn.dataset.delete]))
    );
    on("#dl-cancel", "click", () => ((this._dialog = false), this._render()));
    on("#dl-ok", "change", (e) => ($("#dl-go").disabled = !e.target.checked));
    on("#dl-go", "click", () => this._download());
  }
}

const STYLE = `
  :host { display: block; background: var(--primary-background-color); color: var(--primary-text-color); min-height: 100vh; }
  .page { max-width: 1200px; margin: 0 auto; padding: 24px 16px; font-family: var(--paper-font-body1_-_font-family, Roboto, sans-serif); }
  h1 { font-size: 24px; font-weight: 400; margin: 0 0 8px; }
  .intro { color: var(--secondary-text-color); margin: 0 0 12px; }
  .status { display: flex; flex-wrap: wrap; gap: 16px; align-items: center; margin-bottom: 12px; font-size: 14px; }
  .badge { padding: 2px 10px; border-radius: 12px; font-size: 13px; }
  .badge.on { background: var(--success-color, #43a047); color: #fff; }
  .badge.off { background: var(--warning-color, #ffa600); color: #fff; }
  .actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  .spacer { flex: 1; }
  button, a.button { font: inherit; font-size: 14px; padding: 6px 14px; border-radius: 6px; border: 1px solid var(--divider-color); background: var(--card-background-color); color: var(--primary-text-color); cursor: pointer; text-decoration: none; }
  button:disabled { opacity: .5; cursor: default; }
  button.primary { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }
  button.danger { color: var(--error-color, #db4437); }
  button.link { border: none; background: none; color: var(--primary-color); padding: 6px 4px; }
  button.icon { padding: 2px 8px; }
  .filters { margin: 20px 0 8px; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
  .chip { border-radius: 16px; padding: 4px 12px; font-size: 13px; }
  .chip.active { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }
  .row { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }
  .row.more { margin-top: 8px; padding: 8px 12px; background: var(--card-background-color); border-radius: 8px; font-size: 14px; }
  input[type=search] { flex: 1; min-width: 200px; padding: 6px 10px; border-radius: 6px; border: 1px solid var(--divider-color); background: var(--card-background-color); color: var(--primary-text-color); font: inherit; }
  select { font: inherit; padding: 4px; background: var(--card-background-color); color: var(--primary-text-color); border: 1px solid var(--divider-color); border-radius: 4px; }
  .count { color: var(--secondary-text-color); font-size: 13px; }
  table { width: 100%; border-collapse: collapse; background: var(--card-background-color); border-radius: 8px; overflow: hidden; font-size: 14px; }
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--divider-color); vertical-align: top; }
  th { font-weight: 500; color: var(--secondary-text-color); }
  td code { font-size: 12px; word-break: break-word; }
  small { color: var(--secondary-text-color); }
  .nowrap { white-space: nowrap; }
  .err { color: var(--error-color, #db4437); }
  .retry { color: var(--warning-color, #ffa600); }
  mark { background: rgba(3, 169, 244, .18); color: inherit; border-radius: 3px; padding: 0 2px; }
  mark.generic { background: rgba(127, 127, 127, .15); }
  .empty { padding: 32px; text-align: center; color: var(--secondary-text-color); }
  .error { color: var(--error-color, #db4437); }
  .backdrop { position: fixed; inset: 0; background: rgba(0,0,0,.5); display: flex; align-items: center; justify-content: center; z-index: 10; }
  .dialog { background: var(--card-background-color); color: var(--primary-text-color); padding: 24px; border-radius: 12px; max-width: 520px; margin: 16px; }
  .dialog h2 { margin-top: 0; font-weight: 400; }
  .dialog .actions { justify-content: flex-end; margin-top: 16px; }
`;

customElements.define("ai-assistant-log-panel", AiAssistantLogPanel);
