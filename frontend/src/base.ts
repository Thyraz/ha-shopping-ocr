import { LitElement, html, css } from "lit";
import { ApiError, label, request, type Config, type Hass, type Settings } from "./api";
import { strings } from "./strings";

export const icon = (name: string) => html`<ha-icon aria-hidden="true" .icon=${name}></ha-icon>`;

export const common = css`
  :host {
    display: block;
    min-width: 0;
    color: var(--primary-text-color);
    --accent: var(--primary-color);
    --tint: var(--ha-color-fill-primary-normal-resting, color-mix(in srgb, var(--accent) 11%, transparent));
    --link: var(--ha-color-text-primary, var(--accent));
    --surface: var(--ha-card-background, var(--card-background-color));
    --line: var(--divider-color);
    --muted: var(--secondary-text-color);
    --radius: var(--ha-border-radius-lg, 14px);
    --ha-icon-display: inline-flex;
    font: inherit;
    line-height: 1.45;
    overflow-wrap: anywhere;
  }
  *,
  *::before,
  *::after {
    box-sizing: border-box;
  }
  button,
  select,
  input {
    font: inherit;
    color: inherit;
    min-width: 0;
    margin: 0;
  }
  button,
  select {
    cursor: pointer;
  }
  button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    border: 0;
    background: none;
    padding: 9px 14px;
    gap: 8px;
    min-height: 44px;
    font-weight: var(--ha-font-weight-medium, 500);
    border-radius: var(--ha-border-radius-pill, 999px);
    line-height: 1.3;
    text-align: center;
    -webkit-tap-highlight-color: transparent;
  }
  button:disabled {
    opacity: 0.53;
    cursor: default;
  }
  button:not(:disabled):active {
    opacity: 0.8;
  }
  button.primary {
    color: var(--ha-color-on-primary-loud, var(--text-primary-color));
    background: var(--ha-color-fill-primary-loud-resting, var(--accent));
    font-weight: 600;
  }
  button.secondary {
    color: var(--primary-text-color);
    background: var(--tint);
  }
  button.secondary ha-icon {
    color: var(--accent);
  }
  button.round {
    width: 44px;
    padding: 0;
    flex: none;
  }
  @media (hover: hover) {
    button:enabled:hover {
      background-color: var(--tint);
    }
    button.primary:enabled:hover {
      background: var(
        --ha-color-fill-primary-loud-hover,
        color-mix(in srgb, var(--accent) 89%, var(--primary-text-color))
      );
    }
    button.secondary:enabled:hover {
      background: var(
        --ha-color-fill-primary-normal-hover,
        color-mix(in srgb, var(--accent) 18%, transparent)
      );
    }
  }
  :focus-visible {
    outline: 3px solid var(--accent);
    outline-offset: 2px;
  }
  ha-icon {
    flex: none;
    display: inline-flex;
    --mdc-icon-size: 21px;
  }
  .notice {
    margin: 0;
    display: flex;
    gap: 10px;
    align-items: center;
    font-size: 0.94em;
  }
  .notice ha-icon {
    color: var(--warning-color);
  }
  .busy {
    display: inline-block;
    flex: none;
    width: 20px;
    height: 20px;
    border-radius: 50%;
    border: 2px solid currentColor;
    border-right-color: transparent;
    animation: turn 1s linear infinite;
  }
  @keyframes turn {
    to {
      transform: rotate(360deg);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .busy {
      animation: none;
    }
  }
`;

export abstract class ConfiguredElement extends LitElement {
  protected config?: Config;
  protected settings?: Settings;
  protected settingsError?: number;
  protected get t() {
    return strings(this.hass?.language);
  }
  private home?: Hass;
  private fetchId = 0;
  get hass() {
    return this.home!;
  }

  set hass(value: Hass) {
    const old = this.home;
    const changed = old?.user.id !== value?.user.id;
    if (old && changed) this.userChanged();
    this.home = value;
    if (!value) return;
    if (changed || (!old?.connected && value.connected)) {
      this.settings = undefined;
      if (this.isConnected) void this.refresh();
    }
    if (
      !old ||
      changed ||
      old.language !== value.language ||
      old.connected !== value.connected ||
      (this.settings &&
        [this.settings.task_id, ...this.settings.lists].some((id) => old.states[id] !== value.states[id]))
    )
      this.requestUpdate();
  }

  protected userChanged() {}

  connectedCallback() {
    super.connectedCallback();
    if (this.hass) void this.refresh();
  }

  disconnectedCallback() {
    this.fetchId++;
    super.disconnectedCallback();
  }

  setConfig(config: Config) {
    this.config = config;
    this.requestUpdate();
  }

  protected async refresh() {
    const id = ++this.fetchId;
    this.settingsError = undefined;
    try {
      const result = await request<Settings>(this.hass, "config");
      if (id === this.fetchId) this.settings = result;
    } catch (error) {
      if (id === this.fetchId) {
        this.settings = undefined;
        this.settingsError = error instanceof ApiError ? error.status : 503;
      }
    }
    this.requestUpdate();
  }

  protected get destination() {
    return this.config?.entity || this.settings?.lists[0] || "";
  }

  protected renderSetup() {
    const error = this.settingsError;
    return html`<div role="status">
        ${error === 403
          ? this.t.denied
          : error
            ? this.t.unavailable
            : this.settings
              ? this.t.noLists
              : this.t.loading}
      </div>
      ${error || this.settings
        ? html`<button class="secondary" @click=${this.refresh}>${this.t.retry}</button>`
        : ""}`;
  }
}

export class ShoppingEditor extends ConfiguredElement {
  static styles = common;

  private changed(e: CustomEvent) {
    e.stopPropagation();
    const config: Config = { ...this.config, ...e.detail.value };
    config.additional_lists = config.additional_lists?.filter((id) => id !== config.entity);
    if (!config.additional_lists?.length) delete config.additional_lists;
    this.config = config;
    this.requestUpdate();
    this.dispatchEvent(
      new CustomEvent("config-changed", {
        bubbles: true,
        composed: true,
        detail: { config },
      }),
    );
  }

  render() {
    if (!this.config || !this.settings?.lists.length) return this.renderSetup();
    const options = this.settings.lists.map((value) => ({ value, label: label(this.hass, value) }));
    const schema = [
      { name: "title", label: this.t.cardTitle, selector: { text: {} } },
      { name: "icon", label: this.t.icon, selector: { icon: { placeholder: "mdi:cart-outline" } } },
      {
        name: "entity",
        label: this.t.defaultList,
        required: true,
        selector: { select: { options, mode: "dropdown" } },
      },
    ];
    const extra = options.filter((option) => option.value !== this.destination);
    const fields = extra.length
      ? [
          ...schema,
          {
            name: "additional_lists",
            label: this.t.extra,
            selector: { select: { multiple: true, mode: "list", options: extra } },
          },
        ]
      : schema;
    return html`<ha-form
      .hass=${this.hass}
      .data=${{ ...this.config, entity: this.destination }}
      .schema=${fields}
      .computeLabel=${(field: { label: string }) => field.label}
      @value-changed=${this.changed}
    ></ha-form>`;
  }
}
