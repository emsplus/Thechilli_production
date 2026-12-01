"use client";
import { useEffect, useState } from "react";
import { api } from "./api";

/**
 * Face check-in (pos-service docs/FACE_ATTENDANCE.md). Off on most servers (FACE_ENABLED=false): GET /face/status then
 * reads 404/405/501 as "not offered here" (api.faceStatus -> null), so this app behaves exactly as before wherever the
 * owner has not turned it on. The server, not this app, decides whether a tap needs a face check (quick vs. full
 * challenge) -- this file only captures photos and answers whatever challenge /face/challenge hands back.
 */
export interface FaceStatus { offered: boolean; enrolled: boolean; enrolled_at: string | null }
const NOT_OFFERED: FaceStatus = { offered: false, enrolled: false, enrolled_at: null };

/** Reads /face/status once (and again whenever `refreshKey` changes, e.g. right after enrolling). */
export function useFaceStatus(refreshKey: number): { status: FaceStatus } {
  const [status, setStatus] = useState<FaceStatus>(NOT_OFFERED);
  useEffect(() => {
    let live = true;
    api.faceStatus().then((r) => { if (live) setStatus(r ? { offered: true, enrolled: r.enrolled, enrolled_at: r.enrolled_at } : NOT_OFFERED); })
      .catch(() => { if (live) setStatus(NOT_OFFERED); });
    return () => { live = false; };
  }, [refreshKey]);
  return { status };
}

/** A pose the server's liveness challenge is asking for, in the order it should be captured. */
export type FaceAngle = "front" | "left" | "right";
export const ANGLE_HINT: Record<FaceAngle, string> = { front: "Look straight at the camera", left: "Slowly turn your head to your left", right: "Slowly turn your head to your right" };

/** Captures one JPEG frame off a live <video> as a data URL, sized for a quick upload (a face only needs to be legible, not large). */
export function captureFaceFrame(video: HTMLVideoElement): string {
  const scale = Math.min(1, 640 / (video.videoWidth || 640));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(video.videoWidth * scale);
  canvas.height = Math.round(video.videoHeight * scale);
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas 2D context unavailable");
  ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL("image/jpeg", 0.85);
}
