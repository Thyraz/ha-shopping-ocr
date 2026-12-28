import { css } from "lit";

export const reviewStyles = css`
  dialog {
    --pad: 22px;
    background: var(--surface);
    color: var(--primary-text-color);
    font: inherit;
    border: none;
    padding: 0;
    border-radius: var(--ha-border-radius-xl, 22px);
    width: min(940px, 94vw);
    height: min(820px, 90dvh);
    max-width: none;
    max-height: none;
    overflow: hidden;
    box-shadow: var(--ha-card-box-shadow);
    margin: auto;
  }
  dialog[open] {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: auto minmax(0, 1fr) auto;
  }
  dialog::backdrop {
    background: var(--dialog-backdrop-filter-color, rgb(0 0 0 / 48%));
  }
  header,
  .bar,
  .line,
  .tools,
  .source,
  .check {
    display: flex;
    align-items: center;
  }
  header {
    gap: 8px;
    padding: 16px var(--pad);
    border-bottom: 1px solid var(--line);
  }
  .heading {
    container-type: inline-size;
    min-width: 0;
    flex: 1;
  }
  h2 {
    font: inherit;
    font-size: var(--ha-font-size-xl, 1.35em);
    font-weight: 600;
    line-height: 1.3;
    margin: 0;
  }
  .heading span,
  .source span,
  .detail,
  .hint {
    font-size: 0.94em;
    color: var(--muted);
  }
  .heading span {
    display: block;
    white-space: nowrap;
    text-overflow: ellipsis;
    overflow: hidden;
  }
  @container (min-width: 11em) {
    .heading span::before {
      content: "Bring! · ";
    }
  }
  .main {
    display: grid;
    grid-template-columns: minmax(0, 42%) minmax(0, 1fr);
    min-height: 0;
  }
  .original,
  .rows {
    overflow: auto;
    overscroll-behavior: contain;
    min-height: 0;
  }
  .original {
    background: var(--secondary-background-color);
    padding: var(--pad);
    border-right: 1px solid var(--line);
  }
  .original button {
    cursor: zoom-in;
    width: 100%;
    height: 100%;
    padding: 0;
    border-radius: 0;
  }
  .original button:hover {
    background: none;
  }
  .original img {
    width: 100%;
    height: 100%;
    object-fit: contain;
    display: block;
  }
  .original button.zoom {
    cursor: zoom-out;
    width: 190%;
    height: auto;
  }
  .zoom img {
    height: auto;
  }
  .photo-toggle {
    display: none;
  }
  ul,
  fieldset {
    padding: 0;
    margin: 0;
    border: none;
    min-width: 0;
    list-style: none;
  }
  .rows {
    scroll-padding-block: 10px;
    scrollbar-gutter: stable;
  }
  .row {
    padding: 5px 12px;
    border-bottom: 1px solid var(--line);
  }
  .row.line {
    padding-block: 14px;
  }
  .row.problem {
    background: color-mix(in srgb, var(--warning-color) 7%, transparent);
  }
  .check {
    flex: none;
    width: 44px;
    height: 48px;
    justify-content: center;
  }
  label.check {
    cursor: pointer;
  }
  input[type="checkbox"] {
    width: 21px;
    height: 21px;
    cursor: pointer;
    accent-color: var(--accent);
  }
  .product {
    flex: 1;
    text-align: start;
    border-radius: var(--radius);
    padding: 10px;
    justify-content: space-between;
    line-height: 1.45;
    min-width: 0;
  }
  .product > ha-icon {
    color: var(--muted);
    --mdc-icon-size: 19px;
  }
  .copy {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .name {
    font-size: 1.08em;
    font-weight: 600;
  }
  .struck {
    text-decoration: line-through;
  }
  .detail {
    display: flex;
    gap: 4px;
    align-items: center;
    flex-wrap: wrap;
    font-weight: 400;
  }
  .detail s {
    overflow-wrap: anywhere;
    min-width: 0;
  }
  .action {
    display: flex;
    align-items: center;
    gap: 4px;
    color: var(--link);
    font-size: 0.9em;
  }
  .action ha-icon,
  .detail ha-icon {
    --mdc-icon-size: 16px;
  }
  .off .action,
  .off .name {
    color: var(--muted);
  }
  .fields,
  .resolve,
  .report {
    padding: 6px 10px 12px;
    display: grid;
    gap: 10px;
    min-width: 0;
  }
  .report {
    padding: var(--pad);
    background: var(--tint);
  }
  .source {
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 4px 12px;
  }
  .source b {
    font-weight: 500;
    overflow-wrap: anywhere;
    min-width: 0;
  }
  .fields label {
    display: grid;
    gap: 4px;
    color: var(--muted);
    font-size: 0.93em;
    min-width: 0;
  }
  .pair {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
  }
  input[type="text"],
  select {
    color: var(--primary-text-color);
    background: var(--card-background-color);
    border-radius: var(--ha-border-radius-md, 10px);
    border: 1px solid var(--line);
    padding: 10px;
    font-size: max(16px, 1em);
    width: 100%;
    height: 46px;
    text-overflow: ellipsis;
  }
  .tools {
    justify-content: flex-end;
    flex-wrap: wrap;
    gap: 5px;
  }
  .tools button {
    padding: 8px 11px;
  }
  .readings {
    color: var(--muted);
    padding-left: 31px;
  }
  footer {
    padding: 14px var(--pad);
    border-top: 1px solid var(--line);
    display: grid;
    gap: 9px;
  }
  .bar {
    gap: 12px;
  }
  .bar .primary {
    flex: 1;
    min-height: 48px;
  }
  .hint {
    text-align: center;
  }
  @media (max-width: 740px) {
    dialog {
      --pad: 16px;
      height: 100dvh;
      width: 100vw;
      border-radius: 0;
      padding: env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom)
        env(safe-area-inset-left);
    }
    header {
      padding-block: 10px;
      padding-right: 6px;
    }
    .photo-toggle {
      display: inline-flex;
      padding: 8px 12px;
    }
    .main {
      display: block;
    }
    .rows,
    .original {
      height: 100%;
    }
    .original {
      border: 0;
    }
    .main:not(.show-photo) .original,
    .show-photo .rows {
      display: none;
    }
    .row {
      padding-inline: 6px;
    }
    .rows {
      scrollbar-gutter: auto;
    }
  }
  @media (max-width: 520px) {
    h2 {
      font-size: clamp(1em, 6vw, var(--ha-font-size-xl, 1.35em));
    }
    .bar .add span {
      display: none;
    }
    .bar .add {
      width: 48px;
      height: 48px;
    }
    .pair {
      grid-template-columns: 1fr;
    }
  }
  @media (max-height: 460px) {
    header,
    footer {
      padding-block: 5px;
    }
    dialog {
      height: 100dvh;
    }
  }
`;
