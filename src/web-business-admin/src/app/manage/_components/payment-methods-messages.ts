import type { Catalog } from "@/lib/i18n";

/** Manage > Restaurant > Payment methods (PaymentMethodsCard). */
export const MSG = {
  title: { en: "Payment methods", hi: "भुगतान के तरीके", hinglish: "Payment ke tareeke" },
  desc: { en: "Untick a method this restaurant does not take; it disappears from the counter. Cash and udhaar are always there.", hi: "जो तरीका यह रेस्टोरेंट नहीं लेता उसे हटा दें; वह काउंटर से गायब हो जाएगा। नकद और उधार हमेशा रहते हैं।", hinglish: "Jo tareeka yeh restaurant nahi leta use hata dein; woh counter se hat jayega. Cash aur udhaar hamesha rehte hain." },
  card: { en: "Card", hi: "कार्ड", hinglish: "Card" },
  upi: { en: "UPI", hi: "UPI", hinglish: "UPI" },
  save: { en: "Save payment methods", hi: "भुगतान के तरीके सेव करें", hinglish: "Payment ke tareeke save karein" },
  saved: { en: "Payment methods saved", hi: "भुगतान के तरीके सेव हुए", hinglish: "Payment ke tareeke save ho gaye" },
  fail: { en: "Could not save", hi: "सेव नहीं हो सका", hinglish: "Save nahi ho saka" },
} satisfies Catalog;
