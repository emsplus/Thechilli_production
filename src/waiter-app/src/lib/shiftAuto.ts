/**
 * A waiter who works at exactly one outlet should not have to tap "Start shift" before the menu opens (a first screen with one
 * easily missed button looked like "no permission to take orders"). The outlet screen starts that shift by itself, except right
 * after the waiter ended the shift on purpose: then it waits for a tap, like before.
 */
export const NO_AUTO_SHIFT_KEY = "waiter.noAutoShift";

export interface AutoShiftInput { outlets: readonly { id: string }[] | null; hasShift: boolean; failed: boolean; endedOnPurpose: boolean }

/** The one outlet to start a shift at, or null when the waiter has to choose (none, several, a shift already running, ...). */
export function autoShiftOutletId(i: AutoShiftInput): string | null {
  if (i.hasShift || i.failed || i.endedOnPurpose) return null;
  return i.outlets && i.outlets.length === 1 ? i.outlets[0].id : null;
}

type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;
const safe = (): Store | null => { try { return typeof sessionStorage === "undefined" ? null : sessionStorage; } catch { return null; } };

export const endedShiftOnPurpose = (s: Store | null = safe()): boolean => { try { return s?.getItem(NO_AUTO_SHIFT_KEY) === "1"; } catch { return false; } };
export const markShiftEndedOnPurpose = (s: Store | null = safe()): void => { try { s?.setItem(NO_AUTO_SHIFT_KEY, "1"); } catch { /* storage blocked: the shift simply starts again by itself */ } };
export const clearShiftEndedOnPurpose = (s: Store | null = safe()): void => { try { s?.removeItem(NO_AUTO_SHIFT_KEY); } catch { /* ignore */ } };
