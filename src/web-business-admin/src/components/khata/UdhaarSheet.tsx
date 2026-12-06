"use client";

import { useState } from "react";
import { Button, Input, Notice, Sheet } from "@chilli/ui";
import { ApiError } from "@/lib/api";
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

  async function save() {
    if (!customer?.id && (!name.trim() || phone.replace(/\D/g, "").length < 10)) { setErr(t("need")); return; }
    setBusy(true); setErr(null);
    try {
      // A customer chosen on the order is used by id (no retyping). A customer without a mobile number needs it here: that is who owes.
      const who = customer?.id ? { customer_id: customer.id } : { name: name.trim(), phone: phone.trim() };
      await khata.putBill(billId, { ...who, note: note.trim() || undefined }); onDone();
    }
    catch (e) { setErr(e instanceof ApiError ? e.message : t("fail")); }
    finally { setBusy(false); }
  }

  return (
    <Sheet side="bottom" open onOpenChange={(o) => { if (!o && !busy) onClose(); }} title={t("title")} description={t("desc")} locale={locale}
      footer={<div className="flex w-full gap-2">
        <Button className="flex-1" variant="secondary" disabled={busy} onClick={onClose}>{t("cancel")}</Button>
        <Button className="flex-1" variant="primary" loading={busy} onClick={() => void save()}>{t("save")}</Button>
      </div>}>
      <div className="space-y-3 pb-3">
        {err && <Notice tone="danger">{err}</Notice>}
        {known
          ? <p data-testid="udhaar-customer" className="rounded-xl bg-surface-2 px-3 py-2 text-sm"><span className="text-fg-muted">{t("on")} </span><span className="font-semibold text-fg">{customer?.name || customer?.phone}</span>{customer?.name && customer?.phone ? <span className="text-fg-muted"> · {customer.phone}</span> : null}</p>
          : <>
            <Input label={t("name")} value={name} autoComplete="off" onChange={(e) => setName(e.target.value)} />
            <Input label={t("phone")} value={phone} inputMode="tel" autoComplete="off" placeholder="98XXXXXXXX" onChange={(e) => setPhone(e.target.value)} />
          </>}
        <Input label={t("note")} value={note} autoComplete="off" onChange={(e) => setNote(e.target.value)} />
      </div>
    </Sheet>
  );
}
