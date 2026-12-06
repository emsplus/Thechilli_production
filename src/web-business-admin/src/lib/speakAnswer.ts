/** Reads an assistant answer aloud with the browser's own voice (no server, no cost). Markdown marks are dropped so it reads naturally. */
export const canSpeak = () => typeof window !== "undefined" && "speechSynthesis" in window;

export function plainForSpeech(md: string): string {
  return md.replace(/```[\s\S]*?```/g, " ").replace(/[*_`#>]+/g, "").replace(/^\s*[-•]\s+/gm, "").replace(/^\s*\d+\.\s+/gm, "")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1").replace(/\s*\n+\s*/g, ". ").replace(/\s{2,}/g, " ").trim().slice(0, 1200);
}

export function speak(text: string, lang: string): boolean {
  if (!canSpeak()) return false;
  const t = plainForSpeech(text);
  if (!t) return false;
  const s = window.speechSynthesis;
  s.cancel();
  const u = new SpeechSynthesisUtterance(t);
  u.lang = lang;
  const v = s.getVoices().find((x) => x.lang.toLowerCase() === lang.toLowerCase()) ?? s.getVoices().find((x) => x.lang.toLowerCase().startsWith(lang.slice(0, 2).toLowerCase()));
  if (v) u.voice = v;
  s.speak(u);
  return true;
}

export const stopSpeaking = () => { if (canSpeak()) window.speechSynthesis.cancel(); };
