/**
 * Dispatch console: riders and delivery orders, served by delivery-service (its own microservice,
 * delivery-service/app/api/v1/admin.py) -- not pos-service's own /delivery/* (see lib/deliveryApi.ts + DeliveryTab.tsx,
 * a different, self-delivery accept/confirm-payment flow; untouched by this module).
 *
 * This app's server can reach pos-service only (isolated network), so the calls go to pos-service's /dispatch/* (pos-service
 * app/api/v1/dispatch.py), which checks delivery.manage and forwards to delivery-service with its own short-lived token.
 * Same auth, refresh and error mapping as every other screen (src/lib/api.ts); this module never sees delivery-service's token.
 */
import { apiRequest } from "./api";

const request = <T,>(path: string, init: RequestInit = {}) => apiRequest<T>(`/dispatch${path}`, init);
const post = <T,>(path: string, body?: unknown) => request<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
const patch = <T,>(path: string, body: unknown) => request<T>(path, { method: "PATCH", body: JSON.stringify(body) });

export type RiderRole = "rider" | "manager";
/** delivery-service app/schemas.py RiderOut. */
export interface Rider { id: string; name: string; phone: string; role: RiderRole; active: boolean }
/** RiderIn. */
export interface RiderInput { name: string; phone: string; role: RiderRole; outlet_id?: string | null }
/** RiderPatch: omitted fields are unchanged. */
export interface RiderPatchInput { name?: string; active?: boolean }

/** delivery-service's own order status machine (app/models.py ORDER_STATUSES): placed -> accepted -> preparing -> ready
 *  -> out_for_delivery -> delivered, or cancelled at any point. Same vocabulary as pos-service's DeliveryStatus (lib/deliveryApi.ts)
 *  but a different order (this is the rider/dispatch side, after pos-service accepted the order). */
export type DispatchOrderStatus = "placed" | "accepted" | "preparing" | "ready" | "out_for_delivery" | "delivered" | "cancelled";
/** OrderOut. Money fields are paise (int), like pos-service's DeliveryOrder. */
export interface DispatchOrder {
  id: string; pos_order_id: string; order_code: string; status: DispatchOrderStatus; customer_name: string; wa_number: string;
  address_text: string; subtotal: number; delivery_fee: number; tax: number; total: number; payment_mode: string;
  claimed_paid: boolean; payment_confirmed: boolean; rider_id: string | null; offered_rider_id: string | null;
  otp_locked: boolean; created_at: string;
}

export const dispatch = {
  riders: () => request<Rider[]>("/riders"),
  addRider: (b: RiderInput) => post<Rider>("/riders", b),
  patchRider: (id: string, b: RiderPatchInput) => patch<Rider>(`/riders/${id}`, b),
  orders: (status?: DispatchOrderStatus) => request<DispatchOrder[]>(`/orders${status ? `?status=${encodeURIComponent(status)}` : ""}`),
  order: (id: string) => request<DispatchOrder>(`/orders/${id}`),
  /** `riderId` null = auto-assign (delivery-service picks a rider). */
  assign: (orderId: string, riderId: string | null) => post<DispatchOrder>(`/orders/${orderId}/assign`, { rider_id: riderId }),
  resetOtp: (orderId: string) => post<DispatchOrder>(`/orders/${orderId}/otp/reset`),
  overrideDeliver: (orderId: string, reason: string) => post<DispatchOrder>(`/orders/${orderId}/override-deliver`, { reason }),
  cancel: (orderId: string, reason: string) => post<DispatchOrder>(`/orders/${orderId}/cancel`, { reason }),
};
