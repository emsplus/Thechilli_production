import { apiRequest as request, ApiError } from "./api";

/**
 * Aggregator admin (Swiggy / Zomato style marketplaces): aggregator-service/app/api/routes.py.
 *
 * WIRING NOTE: every call below goes to `${API_BASE}/aggregator/...`, the same convention the rest of this file's
 * siblings use for a sibling microservice (e.g. deliveryApi.ts's `/delivery/...`, reportsApi.ts's `/reports/...`):
 * the browser calls pos-service with its ordinary session token, and pos-service is the one that holds the shared
 * secret and mints the signed, tenant-bound JWT aggregator-service's `require_caller` expects, then forwards the
 * call. As of this screen being built, pos-service has no `/aggregator/*` forwarding yet (it already has one for
 * `/delivery/*` and `/payments/*`, see pos-service/app/services/delivery_auth.py and payments_client.py as the
 * template) and aggregator-service is not reachable from the browser some other way (Caddyfile has no route to
 * it). Someone needs to add that pos-service-side proxy (small: a client module + a few routes, mirroring
 * delivery_auth.py) before these screens can reach real data; until then every call here answers ApiError(404).
 * `isMissing` below is exactly the guard the rest of the app uses to hide a section instead of showing an error
 * when a server does not have a route yet, so these screens degrade the same way on an unwired server.
 */

export const isMissing = (e: unknown): boolean =>
  e instanceof ApiError && (e.status === 404 || e.status === 405 || e.status === 501);

/** Registered providers (aggregator-service/app/providers/registry.py); "mock" only exists when the server runs with ENABLE_MOCK_PROVIDER=true (dev only). */
export const AGG_PROVIDERS = ["swiggy", "zomato"] as const;
export type AggProvider = (typeof AGG_PROVIDERS)[number] | string;

export interface StoreMapping {
  id: string; outlet_id: string; provider: string; external_store_id: string; active: boolean; verified: boolean;
  webhook_secret_ref: string; webhook_path: string;
  /** The code the provider must send back, signed with this store's webhook secret, to prove ownership. Cleared once verified. */
  verification_code: string | null;
}
export interface StoreMappingInput { outlet_id: string; provider: string; external_store_id: string; webhook_secret_ref: string }

export interface UnmappedItem { external_item_id: string; name: string; order_ids: string[] }
export interface MenuMappingInput { outlet_id: string; provider: string; external_item_id: string; internal_item_id: string }
export interface MenuMappingResult { promoted_orders: string[] }

export type AggOrderStatus = "needs_mapping" | "received" | "accepted" | "ready" | "dispatched" | "delivered" | "rejected" | "cancelled";
export const AGG_ORDER_STATUSES: readonly AggOrderStatus[] = ["needs_mapping", "received", "accepted", "ready", "dispatched", "delivered", "rejected", "cancelled"];
export interface AggOrderItem { line_no: number; external_item_id: string; internal_item_id: string | null; name: string; quantity: number; unit_price_minor: number }
export interface AggOrder {
  id: string; provider: string; external_order_id: string; outlet_id: string; status: AggOrderStatus;
  total_minor: number; currency: string; pos_state: string | null; pos_order_id: string | null;
  pos_reject_code: string | null; pos_reject_reason: string | null; items: AggOrderItem[];
}
/** POST /orders/{id}/{action}; the server 409s (illegal_transition) on an action the order's current status does not allow. */
export type AggOrderAction = "accept" | "reject" | "ready" | "dispatch" | "deliver" | "cancel";
export const AGG_ORDER_ACTIONS: readonly AggOrderAction[] = ["accept", "reject", "ready", "dispatch", "deliver", "cancel"];
/** Actions whose ActionIn.reason is worth asking for in the UI (optional on every action server-side; these read oddly without one). */
export const AGG_ACTION_NEEDS_REASON: ReadonlySet<AggOrderAction> = new Set(["reject", "cancel"]);

export interface AggJob { id: string; kind: string; provider: string; status: string; attempts: number; next_attempt_at: string | null; last_error: string | null }

export interface MenuSyncItem { internal_item_id: string; name: string; price_minor: number; available?: boolean }
export interface MenuSyncInput { outlet_id: string; provider: string; version: string; items: MenuSyncItem[] }
export interface MenuSyncResult { job_id: string | null; unmapped_internal_item_ids: string[] }

export interface AvailabilityInput { outlet_id: string; internal_item_id: string; available: boolean; version: string }

export interface PayoutLineInput { external_order_id: string; gross_minor: number; commission_minor: number; net_minor: number }
export interface PayoutInput {
  provider: string; external_payout_id: string; currency: string; period_start: string; period_end: string;
  gross_minor: number; commission_minor: number; fees_minor?: number; net_minor: number; lines: PayoutLineInput[];
}
export interface Payout {
  id: string; provider: string; external_payout_id: string; status: string; discrepancies: unknown;
  lines: { external_order_id: string; match_status: string }[];
}

const put = <T,>(path: string, body: unknown) => request<T>(path, { method: "PUT", body: JSON.stringify(body) });
const post = <T,>(path: string, body?: unknown) => request<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
const qs = (q: Record<string, string | undefined>) => { const e = Object.entries(q).filter(([, v]) => v); return e.length ? "?" + e.map(([k, v]) => `${k}=${encodeURIComponent(v!)}`).join("&") : ""; };

export const aggregatorApi = {
  // ---- store mappings (outlet <-> provider store id)
  storeMappings: () => request<StoreMapping[]>("/aggregator/store-mappings"),
  createStoreMapping: (b: StoreMappingInput) => post<StoreMapping>("/aggregator/store-mappings", b),

  // ---- menu mappings (internal item <-> aggregator SKU)
  unmappedItems: (outletId: string, provider: string) => request<UnmappedItem[]>(`/aggregator/menu-mappings/unmapped${qs({ outlet_id: outletId, provider })}`),
  mapMenuItem: (b: MenuMappingInput) => put<MenuMappingResult>("/aggregator/menu-mappings", b),
  menuSync: (b: MenuSyncInput) => post<MenuSyncResult>("/aggregator/menu-sync", b),
  availability: (b: AvailabilityInput) => post<{ providers_queued: string[] }>("/aggregator/availability", b),

  // ---- orders queue
  orders: (f: { status?: string; pos_state?: string } = {}) => request<AggOrder[]>(`/aggregator/orders${qs(f)}`),
  order: (id: string) => request<AggOrder>(`/aggregator/orders/${id}`),
  orderAction: (id: string, action: AggOrderAction, reason?: string | null) => post<AggOrder>(`/aggregator/orders/${id}/${action}`, reason ? { reason } : {}),

  // ---- background sync jobs (read-only from here: POST /jobs/run is worker-only, no tenant credential may call it)
  jobs: (status?: string) => request<AggJob[]>(`/aggregator/jobs${qs({ status })}`),

  // ---- settlements / payout reconciliation
  importPayout: (b: PayoutInput) => post<Payout>("/aggregator/settlements/import", b),
  reconcilePayout: (id: string) => post<Payout>(`/aggregator/settlements/${id}/reconcile`),
};
