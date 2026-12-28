import { LitElement, html, nothing } from "lit";
import { ApiError, endpoint, label, request, type Draft, type Hass } from "./api";
import { common, icon } from "./base";
import { Review, type Choice } from "./choices";
import { strings } from "./strings";
import { reviewStyles } from "./review-styles";

export class ShoppingReview extends LitElement {
  static styles = [common, reviewStyles];
  static properties = {
    hass: { attribute: false },
    draft: { attribute: false },
    photo: { attribute: false },
  };
  declare hass: Hass;
  declare draft: Draft;
  declare photo: string;
  submitting = false;
  private model!: Review;
  private result?: Draft;
  private expanded?: Choice;
  private showPhoto = false;
  private zoom = false;
  private message = "";
  private needsCheck = false;
  private retry = new Set<number>();
  private abort = new AbortController();
  private poll?: number;
  private get t() {
    return strings(this.hass.language);
  }

  protected willUpdate() {
    this.model ??= new Review(this.draft);
  }

  firstUpdated() {
    const dialog = this.renderRoot.querySelector("dialog")!;
    dialog.showModal();
    const viewport = window.visualViewport;
    if (!viewport) return;

    // On mobile, the keyboard may shrink only the visual viewport.
    const fit = () => {
      if (viewport.scale !== 1) return;
      dialog.style.maxHeight = `${viewport.height}px`;
      dialog.style.marginTop = viewport.height < window.innerHeight ? `${viewport.offsetTop}px` : "";
      dialog.querySelector(".fields :focus")?.scrollIntoView({ block: "nearest" });
    };
    const options = { signal: this.abort.signal };
    viewport.addEventListener("resize", fit, options);
    viewport.addEventListener("scroll", fit, options);
    fit();
  }

  disconnectedCallback() {
    this.abort.abort();
    clearTimeout(this.poll);
    this.renderRoot.querySelector("dialog")?.close();
    super.disconnectedCallback();
  }

  private finish(detail?: unknown) {
    this.dispatchEvent(new CustomEvent("finish", { detail }));
  }

  private close() {
    if (!this.submitting) this.finish();
  }

  private cancel(e: Event) {
    e.preventDefault();
    if (this.showPhoto) {
      this.showPhoto = false;
      this.requestUpdate();
    } else this.close();
  }

  private async submit(check = false) {
    if (
      this.submitting ||
      (!check && (this.needsCheck || (this.result ? !this.retry.size : this.model.blocked)))
    )
      return;
    this.submitting = true;
    this.showPhoto = false;
    this.message = "";
    this.requestUpdate();
    const latest = this.result ?? this.draft;
    const base = endpoint(latest);
    const signal = this.abort.signal;
    try {
      const current = check
        ? await request<Draft>(this.hass, base, { signal })
        : await request<Draft>(this.hass, base + (this.result ? "/retry" : "/apply"), {
            signal,
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              revision: latest.revision,
              entity_id: latest.entity_id,
              ...(this.result ? { indices: [...this.retry] } : this.model.submission()),
            }),
          });
      if (signal.aborted) return;
      this.needsCheck = false;
      if (!current.import) return;
      this.result = current;
      this.retry = new Set(current.import.retryable);
      if (current.import.state === "complete") {
        this.submitting = false;
        this.finish(current.import.counts);
      } else if (current.import.state === "running") {
        this.needsCheck = true;
        this.poll = window.setTimeout(() => this.submit(true), 1500);
      } else {
        this.expanded = undefined;
        void this.updateComplete.then(() => this.renderRoot.querySelector(".rows")?.scrollTo(0, 0));
      }
    } catch (error) {
      if (signal.aborted) return;
      const status = error instanceof ApiError ? error.status : 0;
      if (status === 404) this.finish("expired");
      else if (status === 400 || status === 413) this.message = this.t.rejected;
      else {
        this.needsCheck = true;
        this.message = status === 403 ? this.t.denied : this.t.disconnected;
      }
    } finally {
      this.submitting = false;
      this.requestUpdate();
    }
  }

  private focusRow(index: number, edit = false) {
    void this.updateComplete.then(() => {
      const row = this.renderRoot.querySelectorAll<HTMLElement>(".row")[index];
      row?.querySelector<HTMLElement>(edit ? "input[type=text]" : ".product")?.focus({ preventScroll: true });
      row?.scrollIntoView({ block: "nearest" });
    });
  }

  private toggle(row: Choice, index: number) {
    this.expanded = this.expanded === row ? undefined : row;
    this.requestUpdate();
    this.focusRow(index, !!this.expanded);
  }

  private add() {
    this.showPhoto = false;
    this.model.add();
    this.expanded = this.model.rows.at(-1);
    this.requestUpdate();
    this.focusRow(this.model.rows.length - 1, true);
  }

  private decide(row: Choice, only = false) {
    if (only) {
      for (const other of this.model.repeats(row)) other.selected = other === row;
    }
    row.confirmed = true;
    this.expanded = undefined;
    this.requestUpdate();
    this.focusRow(this.model.rows.indexOf(row));
  }

  private confirmation(row: Choice) {
    if (row.confirmed) return this.t.done;
    return row.line?.match === "ambiguous" && row.target === "NONE" && this.model.candidates.length
      ? this.t.detached
      : this.t.confirm;
  }

  private fields(row: Choice, index: number) {
    const t = this.t;
    const groups = this.draft.candidates;
    const related = this.model.candidates.find((item) => item.ref === row.line?.ref);
    return html`<div class="fields">
      ${row.line ? html`<div class="source"><span>${t.original}</span><b>${row.line.raw}</b></div>` : nothing}
      ${related
        ? html`<div class="source">
            <span>${t.previous}</span> <b>${related.name} ${related.description}</b>
          </div>`
        : nothing}
      <div class="pair">
        <label
          >${t.name}
          <input
            type="text"
            maxlength="256"
            autocomplete="off"
            .value=${row.name}
            @input=${(e: Event) => {
              this.model.changeName(row, (e.target as HTMLInputElement).value);
              this.requestUpdate();
            }}
          />
        </label>
        <label
          >${t.detail}
          <input
            type="text"
            maxlength="1024"
            autocomplete="off"
            .value=${row.specification}
            @input=${(e: Event) => {
              row.specification = (e.target as HTMLInputElement).value;
              row.selected = true;
              this.requestUpdate();
            }}
          />
        </label>
      </div>
      ${row.line && groups && this.model.candidates.length
        ? html`<label
            >${t.choose}
            <select
              @change=${(e: Event) => {
                this.model.choose(row, (e.target as HTMLSelectElement).value);
                this.requestUpdate();
              }}
            >
              <option value="NONE" .selected=${row.target === "NONE"}>${t.detached}</option>
              ${[groups.open_items, groups.recent_items].map((items, i) =>
                items.length
                  ? html` <optgroup label=${i ? t.recent : t.open}>
                      ${items.map(
                        (item) =>
                          html`<option value=${item.ref} .selected=${row.target === item.ref}>
                            ${item.name} ${item.description}
                          </option>`,
                      )}
                    </optgroup>`
                  : nothing,
              )}
            </select>
          </label>`
        : nothing}
      <div class="tools">
        ${!row.line
          ? html`<button
              @click=${() => {
                this.model.rows.splice(index, 1);
                this.expanded = undefined;
                this.requestUpdate();
                this.renderRoot.querySelector<HTMLElement>(".add")?.focus();
              }}
            >
              ${icon("mdi:delete-outline")}${t.remove}
            </button>`
          : nothing}
        <button
          class="secondary"
          ?disabled=${!row.name.trim() || this.model.conflict(row)}
          @click=${() => this.decide(row)}
        >
          ${this.confirmation(row)}
        </button>
      </div>
    </div>`;
  }

  private renderRow(row: Choice, index: number) {
    const t = this.t;
    const action = this.model.action(row);
    const symbols = {
      newItem: "plus",
      variant: "plus-box-multiple-outline",
      reopen: "restore",
      update: "pencil-outline",
      existing: "check",
      manual: "plus",
    };
    const old = this.model.target(row);
    const compare =
      old && (action === "update" || action === "reopen") && old.description !== row.specification;
    const problem = this.model.unresolved(row);
    const repeats = this.model.repeats(row);
    const ambiguous = row.line?.match === "ambiguous" && this.model.candidates.length > 0;
    const expanded = row === this.expanded;
    const crossed = row.line?.crossed_out && !row.selected;
    const message = !row.name.trim()
      ? t.required
      : this.model.conflict(row)
        ? t.conflict
        : repeats.length > 1
          ? `${t.repeat} ${repeats.map((item) => this.model.rows.indexOf(item) + 1).join(", ")}`
          : ambiguous
            ? t.ambiguous
            : t.unsure;
    return html`<li class="row ${problem ? "problem" : ""} ${row.selected ? "" : "off"}">
      <div class="line">
        <label class="check">
          <input
            type="checkbox"
            .checked=${row.selected}
            aria-label=${t.select + " " + row.name}
            @change=${(e: Event) => {
              row.selected = (e.target as HTMLInputElement).checked;
              this.requestUpdate();
            }}
          />
        </label>
        <button class="product" aria-expanded=${String(expanded)} @click=${() => this.toggle(row, index)}>
          <span class="copy">
            <span class="name ${crossed ? "struck" : ""}">${row.name || t.name}</span>
            ${compare || row.specification
              ? html`<span class="detail">
                  ${compare ? html`<s>${old.description || "—"}</s> ${icon("mdi:arrow-right")} ` : nothing}
                  ${row.specification || "—"}</span
                >`
              : nothing}
            <span class="action"
              >${icon("mdi:" + (crossed ? "format-strikethrough" : symbols[action]))}
              ${crossed ? t.crossed : t[action]}</span
            >
          </span>
          ${icon(expanded ? "mdi:chevron-up" : "mdi:pencil-outline")}
        </button>
      </div>
      ${problem
        ? html`<div class="resolve">
            <div class="notice">${icon("mdi:alert-circle-outline")}${message}</div>
            ${repeats.length > 1
              ? html`<div class="readings">${repeats.map((item) => item.line!.raw).join(" · ")}</div>`
              : nothing}
            ${!expanded && !this.model.conflict(row) && row.name.trim()
              ? html`<div class="tools">
                  ${repeats.length > 1
                    ? html`<button @click=${() => this.decide(row, true)}>${t.only}</button>`
                    : nothing}
                  ${ambiguous
                    ? html`<button @click=${() => this.toggle(row, index)}>${t.assign}</button>`
                    : nothing}
                  <button
                    @click=${() => {
                      row.selected = false;
                      this.requestUpdate();
                    }}
                  >
                    ${t.exclude}
                  </button>
                  <button class="secondary" @click=${() => this.decide(row)}>
                    ${this.confirmation(row)}
                  </button>
                </div>`
              : nothing}
          </div>`
        : nothing}
      ${expanded ? this.fields(row, index) : nothing}
    </li>`;
  }

  private outcomes() {
    const batch = this.result!.import!;
    const t = this.t;
    return html`<div class="report" role="status">
        <strong>${batch.state === "running" ? t.importing : t.partial}</strong>
        <span>${t.summary(batch.counts)}</span>
        ${batch.rows.some((r) => r.status === "uncertain")
          ? html`<p class="notice">${icon("mdi:alert-circle-outline")}${t.verify}</p>`
          : nothing}
      </div>
      <ul>
        ${batch.rows.map(
          (row, index) =>
            html`<li class="row line">
              ${batch.retryable.includes(index)
                ? html`<label class="check">
                    <input
                      type="checkbox"
                      aria-label=${t.retryRow + " " + row.name}
                      .checked=${this.retry.has(index)}
                      @change=${() => {
                        if (this.retry.has(index)) this.retry.delete(index);
                        else this.retry.add(index);
                        this.requestUpdate();
                      }}
                    />
                  </label>`
                : html`<span class="check"
                    >${icon(
                      row.status === "skipped"
                        ? "mdi:minus"
                        : row.status === "uncertain"
                          ? "mdi:help-circle-outline"
                          : "mdi:check-circle-outline",
                    )}</span
                  >`}
              <div class="copy">
                <strong>${row.name} ${row.specification}</strong>
                <span class="action">${t.status[row.status]}</span>
              </div>
            </li>`,
        )}
      </ul>`;
  }

  render() {
    const t = this.t;
    const disabled = this.submitting || this.needsCheck;
    const batch = this.result?.import;
    const running = batch?.state === "running" && !this.message;
    return html`<dialog aria-labelledby="review-title" @cancel=${this.cancel}>
      <header>
        <div class="heading">
          <h2 id="review-title">${t.review}</h2>
          <span>${label(this.hass, this.draft.entity_id)}</span>
        </div>
        <button
          class="photo-toggle secondary"
          @click=${() => {
            this.showPhoto = !this.showPhoto;
            this.requestUpdate();
          }}
        >
          ${icon(this.showPhoto ? "mdi:format-list-checks" : "mdi:image-outline")}${this.showPhoto
            ? t.items
            : t.photo}
        </button>
        <button class="round" aria-label=${t.close} ?disabled=${this.submitting} @click=${this.close}>
          ${icon("mdi:close")}
        </button>
      </header>
      <div class="main ${this.showPhoto ? "show-photo" : ""}">
        <div class="original">
          <button
            class=${this.zoom ? "zoom" : ""}
            aria-pressed=${String(this.zoom)}
            aria-label=${t.zoom}
            @click=${() => {
              this.zoom = !this.zoom;
              this.requestUpdate();
            }}
          >
            <img src=${this.photo} alt=${t.photo} />
          </button>
        </div>
        <div class="rows">
          <fieldset ?disabled=${disabled}>
            ${batch
              ? this.outcomes()
              : html`<ul>
                  ${this.model.rows.map((row, i) => this.renderRow(row, i))}
                </ul>`}
          </fieldset>
        </div>
      </div>
      <footer>
        ${this.message
          ? html`<p class="notice" role="alert">${icon("mdi:alert-circle-outline")}${this.message}</p>`
          : !batch && this.model.rows.some((row) => this.model.unresolved(row))
            ? html`<div class="hint" role="status">${t.resolve}</div>`
            : nothing}
        <div class="bar">
          ${!batch
            ? html`<button class="add secondary" ?disabled=${disabled} aria-label=${t.add} @click=${this.add}>
                ${icon("mdi:plus")}<span>${t.add}</span>
              </button>`
            : nothing}
          ${batch && !batch.retryable.length && !disabled
            ? html`<button class="primary" @click=${this.close}>${t.close}</button>`
            : html`<button
                class="primary"
                ?disabled=${this.submitting ||
                running ||
                (!this.needsCheck && (batch ? !this.retry.size : this.model.blocked))}
                @click=${() => this.submit(this.needsCheck)}
              >
                ${this.submitting || running
                  ? html`<span class="busy"></span>${t.importing}`
                  : this.needsCheck
                    ? t.check
                    : batch
                      ? t.retryCount(this.retry.size)
                      : t.import(this.model.count)}
              </button>`}
        </div>
      </footer>
    </dialog>`;
  }
}
