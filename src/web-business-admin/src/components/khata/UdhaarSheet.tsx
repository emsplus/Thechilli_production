"use client";

import { useEffect, useRef, useState } from "react";
import { Button, Input, Notice, Sheet } from "@chilli/ui";
import { api, ApiError } from "@/lib/api";
import type { Customer } from "@/lib/types";
import { khata } from "@/lib/khata";
import { useLocale, useMsg } from "@/lib/i18n";

const MSG = {
  title: { en: "Put on udhaar (khata)", hi: "उधार (खाता) में डालें", hinglish: "Udhaar (khata) mein dalein" },
  desc: { en: "The bill stays unpaid and is added to this customer's khata. They can pay later, in parts.", hi: "बिल अनपेड रहेगा और इस ग्राहक के खाते में जुड़ेगा। वे बाद में, किस्तों में दे सकते हैं।", hinglish: "Bill unpaid rahega aur is customer ke khata mein judega. Wo baad mein, kisht mein de sakte hain." },
  name: { en: "Customer name", hi: "ग्राहक का नाम", hinglish: "Customer ka naam" },
  phone: { en: "Mobile number", hi: "मोबाइल नंबर", hinglish: "Mobile number" },
  on: { en: "On the khata of", hi: "इस ग्राहक के खाते में:", hinglish: "Khata mein:" },
  note: { en: "Note (optional)", hi: "नोट (वैकल्पिक)", hinglish: "Note (optional)" },
  save: { en: "Put on khata", hi: "खाते में डालें", hinglish: "Khata mein dalein" },
  cancel: { en: "Cancel", hi: "रद्द करें", hinglish: "Cancel" },
  find: { en: "Existing customers", hi: "पुराने ग्राहक", hinglish: "Purane customers" },
  retry: { en: "Try again", hi: "फिर कोशिश करें", hinglish: "Phir koshish karein" },
  need: { en: "Enter the name and the 10-digit mobile number.", hi: "नाम और 10 अंकों का मोबाइल नंबर डालें।", hinglish: "Naam aur 10 digit ka mobile number dalein." },
  fail: { en: "Could not save. Please try again.", hi: "सेव नहीं हो सका। फिर कोशिश करें।", hinglish: "Save nahi ho saka. Phir koshish karein." },
};

/** Counter sheet: puts a made (unpaid) bill on a customer's khata. Name + mobile number are required: that is who owes. */
export function UdhaarSheet({ billId, onClose, onDone, customer }: {
  billId: string; onClose: () => void; onDone: () => void;
  /** The customer already chosen on the order / bill: never asked for again. Only what is missing (e.g. a mobile number) is asked. */
  customer?: { id?: string | null; name?: string | null; phone?: string | null } | null;
}) {
  const t = useMsg(MSG);
  const { locale } = useLocale();
  const [name, setName] = useState(customer?.name ?? "");
  const [phone, setPhone] = useState(customer?.phone ?? "");
  const known = !!customer?.id || (!!customer?.name?.trim() && (customer?.phone ?? "").replace(/\D/g, "").length >= 10);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [found, setFound] = useState<Customer[]>([]);

  // Old customers: typing a name (or number) lists the matches; tapping one puts the bill on their khata at once.
  useEffect(() => {
    const q = name.trim();
    if (known || q.length < 2) { setFound([]); return; }
    let live = true;
    const h = setTimeout(() => { api.customers(q).then((r) => { if (live) setFound(r.slice(0, 6)); }).catch(() => {}); }, 200);
    return () => { live = false; clearTimeout(h); };
  }, [name, known]);

  async function save(who?: { customer_id: string }) {
    const target = who ?? (customer?.id ? { customer_id: customer.id } : null);
    if (!target && (!name.trim() || phone.replace(/\D/g, "").length < 10)) { setErr(t("need")); return; }
    setBusy(true); setErr(null);
    try {
      // A customer chosen on the order is used by id (no retyping); a new one needs name + mobile: that is who owes.
      await khata.putBill(billId, { ...(target ?? { name: name.trim(), phone: phone.trim() }), note: note.trim() || undefined }); onDone();
    }
    catch (e) { setErr(e instanceof ApiError ? e.message : t("fail")); }
    finally { setBusy(false); }
  }

  // The customer is already on the order: nothing to confirm, the bill goes on their khata straight away (the sheet only opens if that fails).
  const auto = useRef(false);
  useEffect(() => {
    if (known && !auto.current) { auto.current = true; void save(); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  if (known && !err) return null;

  return (
    <Sheet side="bottom" open onOpenChange={(o) => { if (!o && !busy) onClose(); }} title={t("title")} description={t("desc")} locale={locale}
      footer={<div className="flex w-full gap-2">
        <Button className="flex-1" variant="secondary" disabled={busy} onClick={onClose}>{t("cancel")}</Button>
        <Button className="flex-1" variant="primary" loading={busy} onClick={() => void save()}>{known ? t("retry") : t("save")}</Button>
      </div>}>
      <div className="space-y-3 pb-3">
        {err && <Notice tone="danger">{err}</Notice>}
        {known
          ? <p data-testid="udhaar-customer" className="rounded-xl bg-surface-2 px-3 py-2 text-sm"><span className="text-fg-muted">{t("on")} </span><span className="font-semibold text-fg">{customer?.name || customer?.phone}</span></p>
          : <>
            <Input label={t("name")} value={name} autoComplete="off" onChange={(e) => setName(e.target.value)} />
            {found.length > 0 && (
              <ul aria-label={t("find")} className="divide-y divide-border overflow-hidden rounded-xl border border-border">
                {found.map((c) => (
                  <li key={c.id}><button type="button" disabled={busy} onClick={() => void save({ customer_id: c.id })} className="flex min-h-11 w-full items-center justify-between gap-2 px-3 py-2 text-left text-sm hover:bg-surface-2">
                    <span className="font-semibold text-fg">{c.name || c.phone}</span><span className="text-fg-muted">{c.name ? c.phone : ""}</span>
                  </button></li>
                ))}
              </ul>
            )}
            <Input label={t("phone")} value={phone} inputMode="tel" autoComplete="off" placeholder="98XXXXXXXX" onChange={(e) => setPhone(e.target.value)} />
          </>}
        <Input label={t("note")} value={note} autoComplete="off" onChange={(e) => setNote(e.target.value)} />
      </div>
    </Sheet>
  );
}
