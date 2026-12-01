# Face check-in v1

Optional, server-verified face check for staff attendance. Ported from the EMS codebase's own face-recognition
backend (ArcFace + MiniFASNet anti-spoof + a liveness challenge), not built from scratch, and adapted to this
multi-tenant schema (every table has its own `restaurant_id`, RLS via `app/core/rls.py`).

**Off by default** (`FACE_ENABLED=false` in `app/core/config.py`). While off, every `/face/*` route and the
`face_challenge_id`/`face_frames` fields on clock-in/out answer `404`/are ignored exactly as if the feature did not
exist, so nothing changes for a restaurant that has not turned it on. Clock in/out keeps working with the plain
button regardless of this setting.

## How it works

1. `GET /face/status` — is this account enrolled.
2. `POST /face/challenge {"purpose": "enroll"|"attendance"|"verify"}` — a single-use challenge: which poses to show
   (`front`, `left`, `right`), valid for 120 seconds. Enrolment always asks for all three; attendance usually asks for
   one straight-on frame ("quick check"), occasionally a full turn check (first attendance tap, a doubtful earlier
   check, or a random spot-check — `app/services/face_liveness.py`).
3. `POST /face/enroll` — the one-time front/left/right capture set, `consent: true` required (see below). Refuses if
   already enrolled, or if the face matches another account's enrolled face in the same restaurant ("one face, one
   account").
4. `POST /face/verify` — checks a live face against the caller's own enrolled one.
5. Clock-in/out (`POST /attendance/clock-in|out`) optionally carry `face_challenge_id` + `face_frames` directly, so a
   tap can be verified in the same request instead of a separate `/face/verify` round trip.

The server, not the client, judges pose and liveness: it reads the yaw back out of the submitted photo itself
(`app/services/face_arcface.py`'s pose model) and runs two anti-spoof models over it (`app/services/face_antispoof.py`,
bundled ONNX files under `app/ml/antispoof/`, Apache-2.0, from minivision-ai/Silent-Face-Anti-Spoofing). A frame
already accepted once cannot be replayed (`FaceFrame`, hash + embedding match).

The embedding itself (512-d ArcFace vector, averaged over the enrolment's three angles) is Fernet-encrypted at rest
(`app.core.secretbox`, the same key as TOTP secrets) and never returned by any API or written to the audit log.

## Consent (DPDP Act 2023)

Face data is biometric data under the DPDP Act: it needs this person's own explicit, informed consent, not an
assumed yes from using the app. `POST /face/enroll` requires `consent: true` (a field the person sets by tapping
"I agree" after being shown the text below) and refuses with 422 otherwise; `FaceEnrollment.consented_at` records
when that consent was given.

**Consent text shown before enrolling** (waiter-app `components/FaceCheckSheet.tsx`):

> This saves a mathematical description of your face (not a photo) so clock in/out can check it's really you. It is
> encrypted and used only for attendance at this restaurant. You can withdraw this at any time from Security > Face
> check-in, which deletes it immediately — you may then set it up again whenever you like.

**Withdrawing consent**: `POST /face/me/reset` deletes the caller's own enrollment and remembered frames, no manager
needed (DPDP: withdrawal must be at least as easy as giving consent). `POST /face/{user_id}/reset` (owner/manager,
`face.manage`) does the same for someone else — a lost phone, a face that stopped matching, a genuine re-take.
Neither route touches attendance history.

**Before turning `FACE_ENABLED` on for a real restaurant**, the owner should also have:
- Told staff this is optional and how to opt out (the in-app consent text covers the data itself; a short verbal or
  WhatsApp notice covers the "why" and "you don't have to").
- A data retention/deletion answer for when someone leaves the restaurant (today: the owner/manager resets their
  enrollment manually; there is no automatic retention policy in v1).
- Reviewed this with their own counsel if staff are in a state/sector with extra rules beyond the DPDP Act baseline.

This is a legal/policy checklist, not something code can fully satisfy by itself — v1 gives the consent gate and the
self-service withdrawal the Act requires; the rest is an operational decision for the owner.

## Known limitations (v1)

- **No real posed-photo end-to-end test.** The full enroll → verify flow (real front/left/right photos of a
  consenting person, a genuine head turn) has not been run against this deployment, because no such photo set exists
  in this environment. What *was* verified directly: the ArcFace/MiniFASNet pipeline itself, by hand, against
  insightface's own bundled sample photos (512-d embeddings produced correctly; same-photo similarity ≈1.0; two
  different people well below the match threshold; a flat/printed-style photo scored near-zero "real" by the
  anti-spoof models). A synthetic substitute (perspective-warping a photo to fake a head turn) was tried and
  rejected: the pose model correctly refused to read a believable turn out of a 2D warp (yaw moved under 1° across
  warp strengths from -30% to +30%), which is reassuring for anti-spoofing but means it cannot stand in for a real
  turn either. The first genuine end-to-end proof will be the first real staff member who enrolls.
- **No frontend for the `/face/*` APIs outside waiter-app.** business-admin's own staff-login/attendance screens do
  not yet have the camera UI; only waiter-app (`components/FaceCamera.tsx`, `FaceCheckSheet.tsx`, wired into
  More > Security and the clock-in button on the More page) does.
- Enrolment is mandatory-to-redo, not mandatory-to-have: a restaurant can turn `FACE_ENABLED` on and staff can keep
  clocking in with the plain button indefinitely without ever enrolling. There is no "must enroll" policy in v1.
