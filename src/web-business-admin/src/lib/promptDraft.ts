import { apiRequest as request } from "./api";

/** "Add with a prompt" (pos-service app/api/v1/prompt_draft.py): the server only DRAFTS; the owner reviews, then the normal endpoints save. */
export interface MenuDraftItem { name: string; category: string; new_category: boolean; price: string | null; variants: { name: string; price_delta: string }[];
  /** Set when the text changes the price of a dish already on the menu: saving updates that dish (price only), it does not add a new one. */
  existing_id?: string; category_id?: string; current_price?: string }
export interface StockDraftItem { name: string; base_unit: "g" | "ml" | "pcs"; opening_quantity: string | null; reorder_level: string }
export interface Draft<T> { items: T[]; warnings: string[] }

export const promptDraft = {
  menu: (prompt: string) => request<Draft<MenuDraftItem>>("/menu/ai-draft", { method: "POST", body: JSON.stringify({ prompt }) }),
  stock: (prompt: string) => request<Draft<StockDraftItem>>("/inventory/ai-draft", { method: "POST", body: JSON.stringify({ prompt }) }),
};

/** Price as typed by the owner in the review table; "" / junk -> null (the row cannot be saved until it has one). */
export const priceOf = (v: string): string | null => { const n = Number(v.replace(",", ".")); return v.trim() !== "" && Number.isFinite(n) && n >= 0 ? n.toFixed(2) : null; };
