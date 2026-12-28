import { css, html, nothing } from "lit";
import { ApiError, discard, label, request, type Config, type Draft, type Hass, type Batch } from "./api";
import { common, ConfiguredElement, icon, ShoppingEditor } from "./base";
import { preparePhoto } from "./photo";
import { ShoppingReview } from "./review";

const TYPE = "shopping-ocr-card";
const note = html`<svg viewBox="0 0 106 86" fill="none" aria-hidden="true">
  <path d="M12 43C6 14 53 6 79 15c24 8 26 40 6 57C64 90 18 73 12 43Z" fill="currentColor" opacity=".10" />
  <g transform="rotate(-11 52 43)" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">
    <rect x="28" y="12" width="49" height="62" rx="6" fill="currentColor" opacity=".24" />
    <rect x="25" y="9" width="49" height="62" rx="6" fill="var(--surface)" stroke-width="2" />
    <path d="M37 6v8M49 6v8M61 6v8" stroke-width="3" />
    <path d="m33 26 3 3 5-6m-8 16 3 3 5-6m-8 16 3 3 5-6" stroke-width="2.25" />
    <path d="M47 26h18M47 39h14M47 52h10" stroke-width="2.4" opacity=".65" />
  </g>
  <g transform="rotate(32 76 52)" stroke="currentColor" stroke-width="2" stroke-linejoin="round">
    <path d="M72 31q0-5 5-5t5 5v38l-5 10-5-10Z" fill="var(--surface)" />
    <path d="M73 36h8v31h-8Z" fill="currentColor" />
  </g>
  <path
    d="M8 16h10m-5-5v10M87 7v9m-4-4.5h8"
    stroke="currentColor"
    stroke-linecap="round"
    stroke-width="2.5"
  />
</svg>`;

class ShoppingCard extends ConfiguredElement {
  static getConfigElement() {
    return document.createElement(TYPE + "-editor");
  }
  static getStubConfig(hass: Hass) {
    const entity = Object.keys(hass.entities ?? {})
      .sort()
      .find((id) => id.startsWith("todo.") && hass.entities?.[id]?.platform === "bring" && hass.states[id]);
    return entity ? { entity } : {};
  }
  getCardSize() {
    return 4;
  }
  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  private chosen?: string;
  private active?: AbortController;
  private photo?: Blob;
  private url?: string;
  private draft?: Draft;
  private error?: string;
  private summary?: string;
  private timer?: number;
  private get list() {
    return this.chosen || this.destination;
  }

  protected userChanged() {
    this.reset();
    this.chosen = undefined;
  }

  setConfig(config: Config) {
    if (
      this.config &&
      (this.config.entity !== config.entity ||
        String(this.config.additional_lists) !== String(config.additional_lists))
    ) {
      this.reset();
      this.chosen = undefined;
    }
    super.setConfig(config);
  }

  disconnectedCallback() {
    this.reset();
    super.disconnectedCallback();
  }

  // Browsers need not disconnect custom elements on a full page reload.
  private readonly onPageHide = () => this.reset();

  private reset() {
    window.removeEventListener("pagehide", this.onPageHide);
    clearTimeout(this.timer);
    this.active?.abort();
    this.active = undefined;
    if (this.url) URL.revokeObjectURL(this.url);
    if (this.draft && !this.renderRoot?.querySelector<ShoppingReview>("shopping-ocr-review")?.submitting) {
      discard(this.hass, this.draft);
    }
    this.photo = this.url = this.draft = this.summary = this.error = undefined;
    this.requestUpdate();
  }

  private finish(event: CustomEvent<Batch["counts"] | "expired" | undefined>) {
    const trigger = this.renderRoot.querySelector<HTMLButtonElement>(".capture button");
    this.reset();
    if (event.detail === "expired") this.error = this.t.expired;
    else if (event.detail) {
      this.summary = this.t.summary(event.detail);
      this.timer = window.setTimeout(() => {
        this.summary = undefined;
        this.requestUpdate();
      }, 6500);
    }
    void this.updateComplete.then(() => trigger?.focus({ preventScroll: true }));
  }

  private pick(id: string) {
    this.renderRoot.querySelector<HTMLInputElement>("#" + id)?.click();
  }

  private selected(event: Event) {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = "";
    if (!file || !this.settings || this.active || this.draft) return;
    this.reset();
    this.url = URL.createObjectURL(file);
    window.addEventListener("pagehide", this.onPageHide);
    void this.analyze(file);
  }

  private async analyze(file?: File) {
    if (!this.settings || this.active || !this.url) return;
    const { task_id, send_items } = this.settings;
    const query = new URLSearchParams({ entity_id: this.list, task_id, send_items: String(send_items) });
    const controller = new AbortController();
    const signal = controller.signal;
    clearTimeout(this.timer);
    this.active = controller;
    this.error = undefined;
    this.requestUpdate();
    try {
      if (file) {
        const photo = await preparePhoto(file, this.url, signal);
        if (signal.aborted) return;
        this.photo = photo;
      }
      const result = await request<Draft>(this.hass, "scans?" + query, {
        method: "POST",
        body: this.photo,
        signal,
        headers: { "Content-Type": "image/jpeg" },
      });
      if (signal.aborted) {
        discard(this.hass, result);
        return;
      }
      this.draft = result;
      this.photo = undefined;
    } catch (error) {
      if (signal.aborted) return;
      const status = error instanceof ApiError ? error.status : 0;
      if (!this.photo || [400, 413, 415].includes(status)) {
        this.reset();
        this.error = this.t.unsupported;
      } else if ([401, 403, 409, 503].includes(status)) {
        this.reset();
        this.error = status === 409 ? this.t.changed : status === 503 ? this.t.unavailable : this.t.denied;
        void this.refresh();
      } else {
        this.error =
          status === 422
            ? this.t.noProducts
            : status === 504
              ? this.t.timeout
              : error instanceof ApiError && error.code === "invalid_response"
                ? this.t.invalid
                : this.t.failed;
      }
    } finally {
      if (this.active === controller) {
        this.active = undefined;
        this.timer = window.setTimeout(() => {
          this.reset();
          this.error = this.t.expired;
        }, 15 * 60_000);
      }
      this.requestUpdate();
    }
  }

  private renderCard() {
    if (!this.config || !this.settings?.lists.length) return this.renderSetup();
    const { lists, task_id, send_items } = this.settings;
    const choices = [...new Set([this.destination, ...(this.config.additional_lists || [])])].filter(
      (id) => id === this.destination || id === this.list || lists.includes(id),
    );
    const available = (id: string) => {
      const state = this.hass.states[id];
      return state && state.state !== "unavailable";
    };
    const valid = lists.includes(this.list) && available(this.list) && available(task_id);
    const target = lists.includes(this.list) ? label(this.hass, this.list) : this.t.listUnavailable;
    const locked = Boolean(this.url);
    const task = label(this.hass, task_id);
    const t = this.t;
    return html`<div class="top">
        <div class="identity">
          <div class="title">
            ${icon(this.config.icon || "mdi:cart-outline")}
            <h2>${this.config.title?.trim() || t.title}</h2>
          </div>
          <div class="list">
            <span>Bring!</span><span aria-hidden="true">·</span>
            ${choices.length === 1
              ? html`<strong>${target}</strong>`
              : html`<label class="picker"
                  ><select
                    aria-label=${t.defaultList}
                    ?disabled=${locked}
                    @change=${(e: Event) => {
                      this.reset();
                      this.chosen = (e.target as HTMLSelectElement).value;
                    }}
                  >
                    ${choices.map(
                      (id) =>
                        html`<option value=${id} .selected=${id === this.list}>
                          ${lists.includes(id) ? label(this.hass, id) : t.listUnavailable}
                        </option>`,
                    )}</select
                  >${icon("mdi:chevron-down")}</label
                >`}
          </div>
        </div>
        ${note}
      </div>
      <input hidden id="camera" type="file" accept="image/*" capture="environment" @change=${this.selected} />
      <input hidden id="gallery" type="file" accept="image/*" @change=${this.selected} />
      ${this.error
        ? html`<p class="notice" role="alert">${icon("mdi:alert-circle-outline")}${this.error}</p>`
        : nothing}
      ${this.summary
        ? html`<p class="notice success" role="status">${icon("mdi:check-circle-outline")}${this.summary}</p>`
        : nothing}
      ${!valid && !this.error && (choices.length > 1 || lists.includes(this.list))
        ? html`<p class="notice" role="alert">
            ${icon("mdi:alert-circle-outline")} ${!available(task_id) ? t.taskUnavailable : t.listUnavailable}
          </p>`
        : nothing}
      ${this.active
        ? html`<div class="progress" role="status">
            <span class="busy"></span>${t.working}<button @click=${this.reset}>${t.cancel}</button>
          </div>`
        : this.error && this.photo
          ? html`<div class="capture">
              <button class="primary" ?disabled=${!valid} @click=${() => this.analyze()}>${t.retry}</button>
              <button class="secondary" @click=${this.reset}>${t.cancel}</button>
            </div>`
          : html`<div class="capture">
              <button class="primary" ?disabled=${!valid} @click=${() => this.pick("camera")}>
                ${icon("mdi:camera-outline")}${t.camera}
              </button>
              <button class="secondary" ?disabled=${!valid} @click=${() => this.pick("gallery")}>
                ${icon("mdi:image-outline")}${t.gallery}
              </button>
            </div>`}
      <div class="sharing">
        ${icon(send_items ? "mdi:creation-outline" : "mdi:image-outline")}
        <span>${send_items ? t.sharing(task) : t.private(task)}</span>
      </div>`;
  }

  render() {
    return html`<ha-card><div class="body">${this.renderCard()}</div></ha-card> ${this.draft
        ? html`<shopping-ocr-review
            .hass=${this.hass}
            .draft=${this.draft}
            .photo=${this.url}
            @finish=${this.finish}
          ></shopping-ocr-review>`
        : nothing}`;
  }

  static styles = [
    common,
    css`
      ha-card {
        display: block;
        container-type: inline-size;
      }
      .body {
        display: grid;
        gap: 14px;
        padding: 16px 18px 17px;
      }
      .top,
      .title,
      .list,
      .sharing,
      .progress {
        display: flex;
        align-items: center;
        gap: 9px;
        min-width: 0;
      }
      .top {
        justify-content: space-between;
      }
      .top svg {
        width: clamp(72px, 24%, 106px);
        flex: none;
        color: var(--accent);
      }
      .identity {
        flex: 1;
        min-width: 0;
      }
      .title ha-icon {
        color: var(--accent);
        --mdc-icon-size: 24px;
      }
      h2 {
        font: inherit;
        font-size: var(--ha-font-size-xl, 1.35em);
        font-weight: 600;
        line-height: 1.25;
        margin: 0;
      }
      .list {
        margin-top: 5px;
        gap: 6px;
        color: var(--muted);
        min-height: 32px;
      }
      .list strong {
        font-weight: 500;
        color: var(--primary-text-color);
      }
      .picker {
        position: relative;
        min-width: 0;
        color: var(--primary-text-color);
      }
      .picker ha-icon {
        --mdc-icon-size: 18px;
        position: absolute;
        top: 50%;
        transform: translateY(-50%);
        right: 6px;
        pointer-events: none;
      }
      select {
        appearance: none;
        border: none;
        font-weight: 500;
        background: var(--tint);
        border-radius: 12px;
        min-height: 44px;
        padding: 0 28px 0 10px;
        max-width: 100%;
        text-overflow: ellipsis;
      }
      option {
        background: var(--card-background-color);
        color: var(--primary-text-color);
      }
      .capture {
        display: grid;
        grid-template-columns: 1.26fr 1fr;
        gap: 10px;
      }
      .capture button {
        min-height: 48px;
        padding: 10px;
      }
      .sharing {
        align-items: flex-start;
        font-size: var(--ha-font-size-s, 0.9em);
        color: var(--muted);
      }
      .sharing ha-icon {
        --mdc-icon-size: 18px;
      }
      .success ha-icon {
        color: var(--success-color);
      }
      .progress {
        flex-wrap: wrap;
      }
      .progress button {
        margin-left: auto;
      }
      @container (max-width:330px) {
        .body {
          padding: 14px;
          gap: 12px;
        }
        .capture {
          gap: 6px;
        }
        .capture button {
          gap: 5px;
          padding: 8px 4px;
        }
        .top svg {
          width: 60px;
        }
      }
      @container (max-width:275px) {
        h2 {
          font-size: 1em;
        }
        .top svg {
          display: none;
        }
        .capture {
          grid-template-columns: 1fr;
        }
        .list {
          flex-wrap: wrap;
        }
      }
    `,
  ];
}

if (!customElements.get(TYPE)) {
  customElements.define("shopping-ocr-review", ShoppingReview);
  customElements.define(TYPE + "-editor", ShoppingEditor);
  customElements.define(TYPE, ShoppingCard);
  const registry = window as Window & { customCards?: object[] };
  (registry.customCards ??= []).push({
    type: TYPE,
    name: "Shopping OCR",
    preview: true,
    description: "Scan and review a handwritten shopping list for Bring!",
  });
}
