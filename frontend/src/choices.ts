import type { Candidate, Draft, Line } from "./api";

export interface Choice {
  line?: Line;
  name: string;
  specification: string;
  selected: boolean;
  confirmed: boolean;
  target: string;
}

export type Action = "newItem" | "existing" | "variant" | "update" | "reopen" | "manual";

export class Review {
  rows: Choice[];
  candidates: Candidate[];
  constructor(public draft: Draft) {
    const groups = draft.candidates;
    this.candidates = groups ? [...groups.open_items, ...groups.recent_items] : [];
    this.rows = draft.lines.map((line) => ({
      line,
      name: line.name,
      specification:
        line.match === "existing"
          ? this.candidates.find((item) => item.ref === line.ref)!.description
          : line.specification,
      selected: !line.crossed_out && line.match !== "existing",
      confirmed: !line.uncertain && line.match !== "ambiguous",
      target: ["existing", "quantity_change", "reactivate"].includes(line.match) ? line.ref : "NONE",
    }));
  }

  target(row: Choice) {
    return this.candidates.find((item) => item.ref === row.target);
  }

  action(row: Choice): Action {
    if (!row.line) return "manual";
    const item = this.target(row);
    if (!item)
      return row.line.match === "different_variant" && row.name === row.line.name ? "variant" : "newItem";
    if (this.draft.candidates?.recent_items.includes(item)) return "reopen";
    return row.specification === item.description ? "existing" : "update";
  }

  changeName(row: Choice, name: string) {
    if (name !== row.name) row.target = "NONE";
    row.name = name;
    row.selected = true;
  }

  choose(row: Choice, ref: string) {
    row.target = ref;
    const target = this.target(row);
    if (target) row.name = target.name;
    row.selected = true;
  }

  // Group only flagged readings. The model decides what the products mean.
  repeats(row: Choice) {
    if (!row.line?.uncertain) return [];
    return this.rows.filter(
      (other) =>
        other.line?.uncertain &&
        (other.line.name === row.line!.name ||
          (row.line!.ref !== "NONE" && other.line.ref === row.line!.ref)),
    );
  }

  changes(row: Choice) {
    return row.selected && this.action(row) !== "existing";
  }

  conflict(row: Choice) {
    return (
      row.target !== "NONE" &&
      this.changes(row) &&
      this.rows.some((other) => other !== row && other.target === row.target && this.changes(other))
    );
  }

  unresolved(row: Choice) {
    return row.selected && (!row.confirmed || !row.name.trim() || this.conflict(row));
  }

  get count() {
    return this.rows.filter((row) => this.changes(row) && !this.unresolved(row)).length;
  }

  get blocked() {
    return this.rows.some((row) => this.unresolved(row)) || this.count === 0;
  }

  add() {
    this.rows.push({ name: "", specification: "", target: "NONE", confirmed: true, selected: true });
  }

  submission() {
    const rows = this.rows
      .filter((row) => row.line)
      .map((row) =>
        row.selected
          ? {
              selected: true,
              name: row.name,
              specification: row.specification,
              confirmed: row.confirmed,
              target_ref: row.target,
            }
          : { selected: false },
      );
    const manual = this.rows
      .filter((row) => !row.line && row.selected)
      .map(({ name, specification }) => ({ name, specification }));
    return { rows, manual };
  }
}
