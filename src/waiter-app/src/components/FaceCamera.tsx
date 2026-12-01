"use client";
import { useEffect, useRef, useState } from "react";

/**
 * Front-facing camera view for face check-in (enroll / attendance), mirrored like a selfie so the person's own turns
 * read naturally on screen. Capture is a plain button press -- the server judges the pose (app/services/face_liveness.py
 * reads the yaw back out of the submitted photo), so nothing here needs to run its own face/landmark model.
 */
export function FaceCamera({ hint, onReady, onFail }: { hint: string; onReady: (video: HTMLVideoElement) => void; onFail: (reason: string) => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let dead = false;
    (async () => {
      try {
        const s = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user", width: { ideal: 960 }, height: { ideal: 960 } }, audio: false });
        if (dead) { s.getTracks().forEach((t) => t.stop()); return; }
        stream.current = s;
        if (video.current) {
          video.current.srcObject = s;
          await video.current.play().catch(() => {});
          setReady(true);
          onReady(video.current);
        }
      } catch (e) {
        if (dead) return;
        const name = (e as { name?: string })?.name;
        onFail(name === "NotAllowedError" || name === "SecurityError" ? "The camera is blocked for this app. Allow the camera in your device settings." :
          name === "NotFoundError" || name === "OverconstrainedError" ? "No front camera was found on this device." :
          "The camera could not start.");
      }
    })();
    return () => { dead = true; stream.current?.getTracks().forEach((t) => t.stop()); stream.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 12 }}>
      <div style={{ position: "relative", width: 240, height: 240, borderRadius: "50%", overflow: "hidden", background: "#000", border: "3px solid var(--border)" }}>
        <video ref={video} playsInline muted style={{ width: "100%", height: "100%", objectFit: "cover", transform: "scaleX(-1)" }} />
      </div>
      <p className="muted small" role="status" aria-live="polite">{ready ? hint : "Starting the camera..."}</p>
    </div>
  );
}
