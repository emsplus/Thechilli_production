"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api } from "@/lib/api";
import { useDialogFocus } from "@/lib/dialogFocus";
import { ANGLE_HINT, captureFaceFrame, type FaceAngle } from "@/lib/face";
import type { FaceProof } from "@/lib/attendance";
import { useOnline } from "@/lib/sync";
import { FaceCamera } from "@/components/FaceCamera";

type View = "consent" | "loading" | "capturing" | "submitting" | "done" | "error";

const CONSENT_TEXT = "This saves a mathematical description of your face (not a photo) so clock in/out can check it's really you. " +
  "It is encrypted and used only for attendance at this restaurant. You can withdraw this at any time from Security > Face check-in, " +
  "which deletes it immediately -- you may then set it up again whenever you like.";

/**
 * Face check-in (docs/FACE_ATTENDANCE.md): a server-issued challenge, one photo per pose it asks for, sent once.
 * `mode="enroll"` always asks for all three poses (front/left/right) and saves them with POST /face/enroll.
 * `mode="attendance"` asks for whatever the server decides this tap needs (usually one straight-on photo; occasionally
 * a full turn check) and hands the finished proof to `onVerified`, which actually performs the clock tap -- the
 * challenge is single-use and expires in ~2 minutes, so this only ever runs online, never queued for later.
 */
export function FaceCheckSheet({ mode, onClose, onEnrolled, onVerified, onSkip }: {
  mode: "enroll" | "attendance";
  onClose: () => void;
  onEnrolled?: () => void;
  onVerified?: (proof: FaceProof) => void;
  /** Offline (attendance mode only): does the plain, no-face clock tap the sheet's own banner promises. Omit to
   *  have "Cancel" just close the sheet instead (e.g. enrolment, where there is no tap to fall back to). */
  onSkip?: () => void;
}) {
  const online = useOnline();
  const dialog = useRef<HTMLDivElement>(null);
  useDialogFocus(dialog, onClose);

  const [view, setView] = useState<View>(mode === "enroll" ? "consent" : "loading");
  const [error, setError] = useState<string | null>(null);
  const [challengeId, setChallengeId] = useState<string | null>(null);
  const [steps, setSteps] = useState<FaceAngle[]>([]);
  const [stepIndex, setStepIndex] = useState(0);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const capturesRef = useRef<{ angle: FaceAngle; photo_base64: string }[]>([]);

  const start = useCallback(() => {
    setError(null); setView("loading"); setStepIndex(0); capturesRef.current = [];
    api.faceChallenge(mode).then((c) => {
      setChallengeId(c.challenge_id);
      setSteps(c.steps.filter((s): s is FaceAngle => s === "front" || s === "left" || s === "right"));
      setView("capturing");
    }).catch((e) => {
      setError(e instanceof ApiError ? e.message : "Could not start the face check. Check your connection and try again.");
      setView("error");
    });
  }, [mode]);

  useEffect(() => { if (online && mode === "attendance") void Promise.resolve().then(start); }, [online, mode, start]);

  function snap() {
    const v = videoRef.current;
    const angle = steps[stepIndex];
    if (!v || !v.videoWidth || !angle) return;
    capturesRef.current = [...capturesRef.current, { angle, photo_base64: captureFaceFrame(v) }];
    if (stepIndex + 1 < steps.length) { setStepIndex(stepIndex + 1); return; }
    void submit();
  }

  async function submit() {
    if (!challengeId) return;
    setView("submitting");
    try {
      if (mode === "enroll") {
        await api.faceEnroll(challengeId, capturesRef.current, true);
        onEnrolled?.();
      } else {
        onVerified?.({ challenge_id: challengeId, frames: capturesRef.current });
      }
      setView("done");
      setTimeout(onClose, 500);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not save this. Please try again.");
      setView("error");
    }
  }

  const title = mode === "enroll" ? "Set up face check-in" : "Face check-in";

  return (
    <div className="sheet" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={dialog} className="voicesheet" onClick={(e) => e.stopPropagation()}>
        <h2 className="voicesheet-title">{title}</h2>
        <div className="voicesheet-body">
          {!online ? (
            <div className="banner err" role="alert">
              Face check-in needs the internet. Connect and try again{onSkip ? ", or use the plain Clock in / out button below." : "."}
            </div>
          ) : view === "consent" ? (
            <p className="muted small">{CONSENT_TEXT}</p>
          ) : view === "error" ? (
            <div className="banner err" role="alert">{error}</div>
          ) : view === "done" ? (
            <p className="muted">{mode === "enroll" ? "Face enrolled." : "Verified."}</p>
          ) : view === "capturing" && steps[stepIndex] ? (
            <FaceCamera hint={ANGLE_HINT[steps[stepIndex]]} onReady={(v) => { videoRef.current = v; }} onFail={(r) => { setError(r); setView("error"); }} />
          ) : (
            <p className="muted small" role="status">{view === "submitting" ? "Saving..." : "Starting the face check..."}</p>
          )}
          {mode === "enroll" && view === "capturing" && (
            <p className="muted small" style={{ textAlign: "center" }}>Step {stepIndex + 1} of {steps.length}</p>
          )}
        </div>
        <div className="row voicesheet-foot">
          <button className="btn grow" onClick={onClose}>Cancel</button>
          {!online && onSkip && <button className="btn primary grow" onClick={onSkip}>Clock in / out without face</button>}
          {view === "consent" && online && <button className="btn primary grow" onClick={start}>I agree, continue</button>}
          {view === "error" && online && <button className="btn grow" onClick={start}>Try again</button>}
          {view === "capturing" && <button className="btn primary grow" onClick={snap}>Capture</button>}
        </div>
      </div>
    </div>
  );
}
