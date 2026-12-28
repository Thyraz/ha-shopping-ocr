export interface Hass {
  language: string;
  connected: boolean;
  user: { id: string };
  states: Record<string, { state: string; attributes: { friendly_name?: string } }>;
  entities?: Record<string, { platform: string }>;
  fetchWithAuth(path: string, init?: RequestInit): Promise<Response>;
}

export interface Config {
  type: string;
  entity?: string;
  additional_lists?: string[];
  title?: string;
  icon?: string;
}

export interface Settings {
  lists: string[];
  task_id: string;
  send_items: boolean;
}

export interface Candidate {
  ref: string;
  name: string;
  description: string;
}

export interface Line {
  name: string;
  raw: string;
  specification: string;
  match: "new" | "existing" | "quantity_change" | "reactivate" | "different_variant" | "ambiguous";
  ref: string;
  uncertain: boolean;
  crossed_out: boolean;
}

export interface Batch {
  state: "running" | "partial" | "complete";
  rows: {
    operation: "add" | "update" | "reactivate" | "existing" | "exclude";
    status: "skipped" | "pending" | "writing" | "succeeded" | "observed" | "failed" | "uncertain";
    name: string;
    specification: string;
    target_ref: string;
  }[];
  counts: { added: number; updated: number; existing: number };
  retryable: number[];
}

export interface Draft {
  scan_id: string;
  entity_id: string;
  revision: number;
  lines: Line[];
  candidates: { open_items: Candidate[]; recent_items: Candidate[] } | null;
  import?: Batch;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public code?: string,
  ) {
    super("Shopping OCR request failed");
  }
}

export async function request<T>(hass: Hass, path: string, init?: RequestInit): Promise<T> {
  const response = await hass.fetchWithAuth("/api/shopping_ocr/" + path, { cache: "no-store", ...init });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new ApiError(response.status, data?.error);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

export function endpoint(draft: Draft) {
  return "scans/" + encodeURIComponent(draft.scan_id);
}

export function discard(hass: Hass, draft: Draft) {
  // A lost connection can prevent dismissal. Server-side expiry still applies.
  void request(hass, endpoint(draft), { method: "DELETE", keepalive: true }).catch(() => {});
}

export function label(hass: Hass, entity: string) {
  return hass.states[entity]?.attributes.friendly_name || entity;
}
