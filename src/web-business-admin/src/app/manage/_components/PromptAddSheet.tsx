"use client";

import { useState } from "react";
import { Sparkles } from "lucide-react";
import { Button, Input, Notice, Sheet, Textarea } from "@chilli/ui";
import { api, ApiError } from "@/lib/api";
import { priceOf, promptDraft, type MenuDraftItem, type StockDraftItem } from "@/lib/promptDraft";
import { uuid } from "@/lib/uuid";
import { useLocale, useMsg } from "@/lib/i18n";
import { useNotify } from "@/lib/useNotify";

const MSG = {
  menuTitle: { en: "Add dishes with a prompt", hi: "प्रॉम्प्ट से डिश जोड़ें", hinglish: "Prompt se dish add karein" },
  stockTitle: { en: "Add stock with a prompt", hi: "प्रॉम्प्ट से स्टॉक जोड़ें", hinglish: "Prompt se stock add karein" },
  menuHint: { en: "Write the dishes with their prices, for example: Chai 20, Masala chai 25 / 35 (Regular / Large) under Hot drinks; Samosa 15 under Snacks.", hi: "डिश और उनके दाम लिखें, जैसे: चाय 20, मसाला चाय 25 / 35 (Regular / Large) Hot drinks में; समोसा 15 Snacks में।", hinglish: "Dish aur unke daam likhein, jaise: Chai 20, Masala chai 25 / 35 (Regular / Large) Hot drinks mein; Samosa 15 Snacks mein." },
  stockHint: { en: "Write the stock with quantities, for example: Milk 20 litre, Sugar 10 kg, 200 paper cups, reorder milk below 5 litre.", hi: "स्टॉक और मात्रा लिखें, जैसे: दूध 20 लीटर, चीनी 10 किलो, 200 पेपर कप।", hinglish: "Stock aur matra likhein, jaise: Milk 20 litre, Sugar 10 kg, 200 paper cups." },
  make: { en: "Make a draft", hi: "ड्राफ्ट बनाएं", hinglish: "Draft banayein" },
  review: { en: "Check the draft. Nothing is saved until you press Save.", hi: "ड्राफ्ट देखें। Save दबाने तक कुछ सेव नहीं होता।", hinglish: "Draft dekhein. Save dabane tak kuch save nahi hota." },
  save: { en: "Save {n}", hi: "{n} सेव करें", hinglish: "{n} save karein" },
  back: { en: "Edit the text", hi: "टेक्स्ट बदलें", hinglish: "Text badlein" },
  needPrice: { en: "Set a price for every dish, or remove it.", hi: "हर डिश का दाम डालें या उसे हटाएं।", hinglish: "Har dish ka daam dalein ya use hata dein." },
  priceChange: { en: "Price change: ₹{from} → new price below", hi: "दाम बदलाव: ₹{from} → नीचे नया दाम", hinglish: "Price change: ₹{from} → naya daam neeche" },
  newCat: { en: "new category", hi: "नई कैटेगरी", hinglish: "nayi category" },
  remove: { en: "Remove", hi: "हटाएं", hinglish: "Hatayein" },
  fail: { en: "Could not make a draft. Please try again.", hi: "ड्राफ्ट नहीं बन सका। फिर कोशिश करें।", hinglish: "Draft nahi ban saka. Phir koshish karein." },
  saved: { en: "Saved {n}", hi: "{n} सेव हुए", hinglish: "{n} save hue" },
  someFailed: { en: "{n} could not be saved: {names}", hi: "{n} सेव नहीं हुए: {names}", hinglish: "{n} save nahi hue: {names}" },
};

/** One sheet for Menu ("Chai 20, Masala chai 25/35 ...") and Inventory ("Milk 20 litre ..."). The model drafts, the owner reviews and edits,
 *  and the normal create endpoints save: nothing is written by the AI itself. */
export function PromptAddSheet({ kind, open, onClose, onDone }: { kind: "menu" | "stock"; open: boolean; onClose: () => void; onDone: () => void }) {
  const t = useMsg(MSG);
  const { locale } = useLocale();
  const toast = useNotify();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [menu, setMenu] = useState<(MenuDraftItem & { priceText: string })[] | null>(null);
  const [stock, setStock] = useState<StockDraftItem[] | null>(null);
  const [warn, setWarn] = useState<string[]>([]);

  const draft = async () => {
    setBusy(true); setErr(null);
    try {
      if (kind === "menu") { const d = await promptDraft.menu(text); setMenu(d.items.map((i) => ({ ...i, priceText: i.price ?? "" }))); setWarn(d.warnings); }
      else { const d = await promptDraft.stock(text); setStock(d.items); setWarn(d.warnings); }
    } catch (e) { setErr(e instanceof ApiError ? e.message : t("fail")); } finally { setBusy(false); }
  };

  const saveMenu = async () => {
    if (!menu) return;
    setBusy(true); setErr(null);
    const cats = new Map((await api.categories().catch(() => [])).map((c) => [c.name.toLowerCase(), c.id]));
    let ok = 0; const bad: string[] = [];
    for (const it of menu) {
      try {
        let cid = cats.get(it.category.toLowerCase());
        if (!cid && !it.existing_id) { const c = await api.createCategory(it.category); cid = c.id; cats.set(it.category.toLowerCase(), cid); }
        const base = priceOf(it.priceText);
        if (base === null) throw new Error("price");
        if (it.existing_id) { // an existing dish: change its price only (no variants sent = sizes / options stay)
          await api.updateItem(it.existing_id, { category_id: it.category_id ?? cid, name: it.name, price: base } as unknown as Parameters<typeof api.updateItem>[1]);
          ok++; continue;
        }
        if (!cid) throw new Error("category");
        await api.createItem({ category_id: cid, name: it.name, price: base, variants: it.variants.map((v, i) => ({ name: v.name, price_delta: v.price_delta, is_default: i === 0 } as { name: string; price_delta: string })) });
        ok++;
      } catch { bad.push(it.name); }
    }
    setBusy(false);
    if (ok) toast.success(t("saved", { n: ok }));
    if (bad.length) { setMenu((m) => (m ?? []).filter((i) => bad.includes(i.name))); setErr(t("someFailed", { n: bad.length, names: bad.join(", ") })); return; }
    onDone(); onClose();
  };

  const saveStock = async () => {
    if (!stock?.length) return;
    setBusy(true); setErr(null);
    try {
      await api.bulkCreateItems({ idempotency_key: uuid(), items: stock.map((i) => ({ name: i.name, base_unit: i.base_unit, reorder_level: i.reorder_level, ...(i.opening_quantity ? { opening_quantity: i.opening_quantity } : {}) })) });
      toast.success(t("saved", { n: stock.length })); onDone(); onClose();
    } catch (e) { setErr(e instanceof ApiError ? e.message : t("fail")); } finally { setBusy(false); }
  };

  const reviewing = kind === "menu" ? menu !== null : stock !== null;
  const rows = kind === "menu" ? (menu?.length ?? 0) : (stock?.length ?? 0);
  const priceMissing = kind === "menu" && !!menu?.some((i) => priceOf(i.priceText) === null);
  return (
    <Sheet side="right" open={open} onOpenChange={(o) => { if (!o && !busy) onClose(); }} title={t(kind === "menu" ? "menuTitle" : "stockTitle")} description={t(kind === "menu" ? "menuHint" : "stockHint")} locale={locale}
      footer={reviewing
        ? <div className="flex w-full gap-2"><Button className="flex-1" variant="secondary" disabled={busy} onClick={() => { setMenu(null); setStock(null); setErr(null); }}>{t("back")}</Button>
            <Button className="flex-1" variant="primary" loading={busy} disabled={rows === 0 || priceMissing} onClick={() => void (kind === "menu" ? saveMenu() : saveStock())}>{t("save", { n: rows })}</Button></div>
        : <Button className="w-full" variant="primary" iconStart={<Sparkles />} loading={busy} disabled={text.trim().length < 3} onClick={() => void draft()}>{t("make")}</Button>}>
      <div className="space-y-3 pb-3">
        {err && <Notice tone="danger">{err}</Notice>}
        {!reviewing && <Textarea label="" value={text} rows={8} onChange={(e) => setText(e.target.value)} maxLength={6000} data-testid="prompt-text" />}
        {reviewing && <p className="text-sm text-fg-muted">{t("review")}</p>}
        {warn.map((w) => <Notice key={w} tone="warning">{w}</Notice>)}
        {priceMissing && <Notice tone="warning">{t("needPrice")}</Notice>}
        {kind === "menu" && menu?.map((it, idx) => (
          <div key={`${it.category}-${it.name}`} className="rounded-xl border border-border bg-surface p-3 space-y-2" data-testid={it.existing_id ? "draft-update" : "draft-item"}>
            <div className="flex items-center justify-between gap-2"><p className="font-semibold">{it.name}</p>
              <button type="button" className="text-sm text-danger underline" onClick={() => setMenu((m) => (m ?? []).filter((_, i) => i !== idx))}>{t("remove")}</button></div>
            <p className="text-xs text-fg-muted">{it.category}{it.new_category ? ` · ${t("newCat")}` : ""}{it.existing_id ? ` · ${t("priceChange", { from: it.current_price ?? "" })}` : ""}{it.variants.length ? ` · ${it.variants.map((v) => `${v.name} +${v.price_delta}`).join(", ")}` : ""}</p>
            <Input label="₹" value={it.priceText} inputMode="decimal" onChange={(e) => setMenu((m) => (m ?? []).map((x, i) => (i === idx ? { ...x, priceText: e.target.value } : x)))} />
          </div>
        ))}
        {kind === "stock" && stock?.map((it, idx) => (
          <div key={it.name} className="flex items-center justify-between gap-2 rounded-xl border border-border bg-surface p-3" data-testid="draft-item">
            <div><p className="font-semibold">{it.name}</p><p className="text-xs text-fg-muted">{it.opening_quantity ?? "-"} {it.base_unit} · alert {it.reorder_level} {it.base_unit}</p></div>
            <button type="button" className="text-sm text-danger underline" onClick={() => setStock((s) => (s ?? []).filter((_, i) => i !== idx))}>{t("remove")}</button>
          </div>
        ))}
      </div>
    </Sheet>
  );
}
