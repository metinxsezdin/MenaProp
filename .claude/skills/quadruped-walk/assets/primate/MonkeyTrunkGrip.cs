// Procedural grip for the P2 monkey on a trunk / branch of any thickness. The climb clip is made for a trunk of radius
// authoredRadius; after the animation this moves each hand and foot onto the real trunk's surface (keeping how far round
// the trunk the paw was, wrapping further on thin trunks), turns the palm / sole to the bark, and bends every finger and toe
// along the bark's curve so the digits really hold it; the thumb / big toe closes from the other side.
// The monkey's root must sit on the trunk's surface with transform.up pointing away from the trunk.
// Call Apply() after the pose is set (LateUpdate does it when playing; edit-mode films call it after SampleAnimation).
using UnityEngine;

[DefaultExecutionOrder(1000)]
public class MonkeyTrunkGrip : MonoBehaviour
{
    public Vector3 axisPoint;                 // a point on the trunk's centre line (world)
    public Vector3 axisDir = Vector3.up;      // trunk direction (world)
    public float radius = 0.3f;               // real trunk radius
    public float authoredRadius = 0.3f;       // the radius the clip was made for
    [Range(0, 1)] public float weight = 1f;
    public float palmPad = 0.02f, digitPad = 0.012f;
    public bool applyInLateUpdate = true;
    public float climbSpeed = 1.29f;          // the clip's speed: a holding paw slides back along the trunk at this speed
    public float claw = 14f;                  // extra bend (deg) of the middle and tip joints, so the digits press in
    public Vector3 clipForwardLocal = Vector3.left;   // the clip's climbing direction in the root's local axes (Blender +X)
    public float dt = 1f / 30f;               // time between Apply() calls (set by the caller when not playing)

    class Limb
    {
        public string name; public Transform a, b, c, dig; public Transform[][] digits; public Transform[] thumb;
        public float contactAlong, alpha, sideSign; public float palmSign; public float prevH = float.NaN, wSm, wVel;
        public bool locked; public Vector3 lockTarget, lockRad, lockFd; public float release = 1f;   // 0..1 slide from the old lock to the free target after letting go   // a held paw stays where it took hold (world; the trunk does not move)
    }
    Limb[] limbs; public string debugText = "";

    Transform Find(string n)
    {
        foreach (var t in GetComponentsInChildren<Transform>(true)) if (t.name == n) return t;
        return null;
    }

    public void Init()   // call while the rig is still in its bind pose (Awake does it when playing)
    {
        if (limbs != null) return;
        limbs = new Limb[4]; int k = 0;
        foreach (var (kind, side) in new[] { ("arm", "left"), ("arm", "right"), ("leg", "left"), ("leg", "right") })
        {
            string p = kind + "_" + side + "_";
            var L = new Limb { name = p, a = Find(p + "a"), b = Find(p + "b"), c = Find(p + "c"), dig = Find(kind == "arm" ? p + "finger" : p + "d") };
            L.digits = new Transform[4][];
            for (int i = 0; i < 4; i++) L.digits[i] = new[] { Find(p + "f" + (i + 1) + "_a"), Find(p + "f" + (i + 1) + "_b"), Find(p + "f" + (i + 1) + "_c") };
            L.thumb = new[] { Find(p + "f0_a"), Find(p + "f0_b") };
            L.contactAlong = kind == "arm" ? 0.6f : 0.7f;      // contact point along the palm / sole bone (share of its length)
            L.alpha = kind == "arm" ? 25f : 20f;               // how much the digits point up the trunk instead of round it
            L.sideSign = side == "left" ? 1f : -1f;
            // which way the palm faces at bind pose: it faces down (-up of the root) there
            // read from the skin's rest pose (bind poses), so it does not depend on the pose Init happens to be called in
            Vector3 pc = L.c.position, pd = L.dig.position, p3 = L.digits[3][0].position, p0 = L.digits[0][0].position, upR = transform.up;
            foreach (var smr in GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                if (smr.sharedMesh == null) continue; var bs = smr.bones; var bp = smr.sharedMesh.bindposes;
                int ic = System.Array.IndexOf(bs, L.c), id = System.Array.IndexOf(bs, L.dig), i3 = System.Array.IndexOf(bs, L.digits[3][0]), i0 = System.Array.IndexOf(bs, L.digits[0][0]);
                if (ic < 0 || id < 0 || i3 < 0 || i0 < 0) continue;
                pc = bp[ic].inverse.GetColumn(3); pd = bp[id].inverse.GetColumn(3); p3 = bp[i3].inverse.GetColumn(3); p0 = bp[i0].inverse.GetColumn(3);
                upR = smr.transform.InverseTransformDirection(transform.up); break;   // all in the mesh's own space
            }
            Vector3 fd = (pd - pc).normalized, ac = (p3 - p0).normalized;
            L.palmSign = Vector3.Dot(Vector3.Cross(fd, ac), -upR) >= 0 ? 1f : -1f;
            limbs[k++] = L;
        }
    }

    public string PalmSigns() { Init(); var t = ""; foreach (var L in limbs) t += L.name + (L.palmSign > 0 ? "+ " : "- "); return t; }

    void Awake() { Init(); }
    void LateUpdate() { if (applyInLateUpdate && Application.isPlaying) Apply(); }

    static float Smooth(float e0, float e1, float x) { float t = Mathf.Clamp01((x - e0) / (e1 - e0)); return t * t * (3 - 2 * t); }

    public void ResetHold() { if (limbs != null) foreach (var L in limbs) { L.prevH = float.NaN; L.locked = false; } }   // a held paw lets go through the release slide   // weights are kept: they ease on (no paw lets go in one frame)
    [Tooltip("Seconds to ease a paw into / out of its hold.")] public float holdEase = 0.15f;
    public bool lockPaws = true;
    [Tooltip("Seconds a paw slides from its hold to the clip's path after letting go (0.3 clicked: the clip lifts the hand off the bark with a sharp turn).")] public float releaseTime = 0.45f;
    public bool hugThick = true; public float hugReach = 1.2f;   // on a trunk thicker than the clip's, the paws keep (hugReach x) the clip's arc, not its angle
    [HideInInspector] public float maxStrain;   // tests: worst (shoulder->wrist distance / arm length) this Apply
    [Range(0, 1)] public float airMap = 1f;   // 1 = a paw in the air is also carried onto the real trunk (no blend between two far places when it takes hold or lets go)   // off = the old behaviour (target recomputed from the clip every frame)

    public void Apply()
    {
        Init(); maxStrain = 0f; if (weight <= 0f) return;
        Vector3 ax = axisDir.normalized, n = Vector3.ProjectOnPlane(transform.up, ax).normalized, e2 = Vector3.Cross(ax, n);
        Vector3 rootP = transform.position;
        // the clip's own frame: it climbs along F (its forward) on a trunk of authoredRadius under it. F may slant from the
        // real trunk's axis (climbing round it in a spiral); paw places are carried over in surface coordinates.
        Vector3 F = Vector3.ProjectOnPlane(transform.TransformDirection(clipForwardLocal), n).normalized, Lat = Vector3.Cross(F, n);
        Vector3 authoredAxis = rootP - n * authoredRadius;            // where the clip thinks the trunk is
        Vector3 realAxis = axisPoint + ax * Vector3.Dot(rootP - axisPoint, ax);
        debugText = "";
        foreach (var L in limbs)
        {
            if (!L.a || !L.b || !L.c || !L.dig) { debugText += L.name + " MISSING "; continue; }
            Vector3 wrist = L.c.position, ball = L.dig.position;
            Vector3 contact = Vector3.Lerp(wrist, ball, L.contactAlong);
            // where the paw is round the authored trunk: s along the clip's climb line, th0 round it
            Vector3 q = contact - authoredAxis; float h = Vector3.Dot(q, F); Vector3 qp = q - F * h;
            float rho0 = qp.magnitude, th0 = Mathf.Atan2(Vector3.Dot(qp, Lat), Vector3.Dot(qp, n));
            float slide = float.IsNaN(L.prevH) ? -climbSpeed : (h - L.prevH) / Mathf.Max(dt, 1e-4f); L.prevH = h;
            if (Mathf.Abs(slide) > 3f * Mathf.Abs(climbSpeed)) slide = -climbSpeed;   // the clip wrapped round: treat as holding (climbSpeed < 0 = clip played backwards, climbing down)
            float hold = Smooth(0.9f, 0.35f, Mathf.Abs(slide + climbSpeed)) * Smooth(authoredRadius + 0.32f, authoredRadius + 0.2f, rho0);
            L.wSm = lockPaws ? Mathf.Clamp01(Mathf.SmoothDamp(L.wSm, hold, ref L.wVel, holdEase, Mathf.Infinity, Mathf.Max(dt, 1e-4f))) : Mathf.MoveTowards(L.wSm, hold, dt * 7f);   // eased, no corners
            if (!lockPaws) L.locked = false; else if (!L.locked && hold > 0.6f && L.wSm > 0.5f) L.locked = true; else if (L.locked && hold < 0.35f) L.locked = false;   // hysteresis: no flicker
            float w = weight * L.wSm;
            debugText += L.name + " rho0 " + rho0.ToString("0.000") + " th0 " + (th0 * Mathf.Rad2Deg).ToString("0") + " h " + h.ToString("0.00") + " w " + w.ToString("0.00") + " | ";
            float wPos = Mathf.Lerp(w, weight, airMap);               // where the paw is: always on the real trunk's surface coordinates
            if (wPos <= 1e-3f) { PushOut(L, realAxis, ax); continue; }
            float lift = Mathf.Max(0f, rho0 - authoredRadius - palmPad) * (1f - L.wSm);   // how far the clip has the paw off its bark
            float k = Mathf.Clamp(Mathf.Sqrt(authoredRadius / Mathf.Max(radius, 0.02f)), 0.75f, 1.7f);
            // arc length to the side of the climb line. Thin trunk: keep the angle (scaled by k): the paws go round it.
            // Thick trunk: keep about the clip's own arc length (a little more, to hug): the paws stay within the arms' reach.
            float lat = hugThick ? Mathf.Clamp(th0, -2.3f, 2.3f) * Mathf.Min(radius * k, authoredRadius * hugReach) : Mathf.Clamp(th0 * k, -2.3f, 2.3f) * radius;
            float dAx = h * Vector3.Dot(F, ax) + lat * Vector3.Dot(Lat, ax);   // surface coordinates on the real trunk
            float dArc = h * Vector3.Dot(F, e2) + lat * Vector3.Dot(Lat, e2);
            float th = dArc / radius;
            Vector3 rad = Mathf.Cos(th) * n + Mathf.Sin(th) * e2;           // outward normal of the bark at the paw
            Vector3 target = realAxis + ax * dAx + rad * (radius + palmPad + lift * airMap);
            bool justLocked = L.locked && L.lockRad == Vector3.zero;
            if (!L.locked)
            {
                if (L.lockRad != Vector3.zero) { L.release = 0f; L.lockRad = Vector3.zero; }          // just let go: slide away from the old hold
                if (L.release < 1f)
                {
                    L.release = Mathf.Min(1f, L.release + dt / Mathf.Max(releaseTime, 1e-3f));
                    float r = L.release * L.release * L.release * (L.release * (6f * L.release - 15f) + 10f);   // smootherstep: the clip lifts the paw off with a sharp corner
                    target = Vector3.Lerp(L.lockTarget, target, r);
                }
            }
            else if (justLocked)
            {   // takes hold where the paw IS: if it was still sliding off its last hold, from that slid place (it jumped 26 cm to the clip's path)
                if (L.release < 1f) { float r = L.release * L.release * L.release * (L.release * (6f * L.release - 15f) + 10f); target = Vector3.Lerp(L.lockTarget, target, r); rad = Vector3.ProjectOnPlane(target - realAxis, ax).normalized; }
                L.lockTarget = target; L.lockRad = rad; L.release = 1f;
            }
            else { target = L.lockTarget; rad = L.lockRad; th = Mathf.Atan2(Vector3.Dot(rad, e2), Vector3.Dot(rad, n)); }
            // palm / sole faces the bark; digits point round the trunk (away from the body) and partly up it
            Vector3 eth = (-Mathf.Sin(th) * n + Mathf.Cos(th) * e2) * Mathf.Sign(Mathf.Abs(lat) < 1e-4f ? L.sideSign * Vector3.Dot(Lat, e2) : lat * Vector3.Dot(Lat, e2));
            float al = L.alpha * Mathf.Deg2Rad;
            Vector3 fdT = (Mathf.Cos(al) * eth + Mathf.Sin(al) * Vector3.ProjectOnPlane(F, rad).normalized).normalized; Vector3 pnT = -rad; fdT = Vector3.ProjectOnPlane(fdT, pnT).normalized;
            if (L.locked) { if (justLocked) L.lockFd = fdT; else fdT = Vector3.ProjectOnPlane(L.lockFd, pnT).normalized; }   // the held paw keeps its turn too
            Vector3 fdC = (ball - wrist).normalized, acC = (L.digits[3][0].position - L.digits[0][0].position).normalized;
            Vector3 pnC = (Vector3.Cross(fdC, acC) * L.palmSign).normalized; acC = Vector3.Cross(pnC, fdC);
            Quaternion Q = Quaternion.LookRotation(fdT, -pnT) * Quaternion.Inverse(Quaternion.LookRotation(fdC, -pnC));
            Q = Quaternion.Slerp(Quaternion.identity, Q, w);
            Quaternion handRot = Q * L.c.rotation;
            Vector3 off = Q * (contact - wrist);
            Vector3 wristT = Vector3.Lerp(wrist, target - off, wPos);
            TwoBoneIK(L.a, L.b, L.c, wristT);
            { float len = Vector3.Distance(L.a.position, L.b.position) + Vector3.Distance(L.b.position, L.c.position); maxStrain = Mathf.Max(maxStrain, Vector3.Distance(L.a.position, wristT) / Mathf.Max(len, 1e-4f)); }
            L.c.rotation = handRot;
            {   // never inside the bark: if the arm could not reach round, push the paw out to the surface
                Vector3 cp = Vector3.Lerp(L.c.position, L.dig.position, L.contactAlong) - realAxis; Vector3 cpp = cp - ax * Vector3.Dot(cp, ax);
                float deficit = radius + palmPad - cpp.magnitude;
                if (deficit > 0.002f && cpp.sqrMagnitude > 1e-8f) { TwoBoneIK(L.a, L.b, L.c, L.c.position + cpp.normalized * deficit); L.c.rotation = handRot; }
            }
            // digits follow the bark's curve
            Vector3 pn = Vector3.Slerp(pnC, pnT, w).normalized;
            foreach (var ch in L.digits) Wrap(ch, pn, rad, ax, w);
            Wrap(L.thumb, pn, rad, ax, w);
            { Vector3 cc = Vector3.Lerp(L.c.position, L.dig.position, L.contactAlong) - realAxis; cc -= ax * Vector3.Dot(cc, ax); debugText += " after gap " + (cc.magnitude - radius).ToString("0.000") + " | "; }
        }
    }

    void PushOut(Limb L, Vector3 realAxis, Vector3 ax)
    {   // a paw in the air must not sink into a trunk thicker than the authored one
        Vector3 c = L.c.position, q = c - realAxis; Vector3 qp = q - ax * Vector3.Dot(q, ax);
        float need = radius + 0.05f - qp.magnitude;
        if (need > 0f && qp.sqrMagnitude > 1e-8f) TwoBoneIK(L.a, L.b, L.c, c + qp.normalized * need);
    }

    // a paw on any round bark (a level branch too): the palm / sole turns flat onto it, the digits turn partly round it and curl
    // over it, the thumb from the other side. Weighted by how close the paw is to the bark (a paw in the air is left alone).
    // k: 0 arm_left, 1 arm_right, 2 leg_left, 3 leg_right. Call after the paw is placed.
    public float WrapPaw(int k, Vector3 axisPoint, Vector3 axisDir, float r, float weight, float across = 0.55f)
    {
        Init(); var L = limbs[k]; if (!L.c || !L.dig || L.digits[3][0] == null || L.digits[0][0] == null) return 0f;
        Vector3 ax = axisDir.normalized, wrist = L.c.position, ball = L.dig.position, contact = Vector3.Lerp(wrist, ball, L.contactAlong);
        Vector3 q = contact - axisPoint; q -= ax * Vector3.Dot(q, ax); float dist = q.magnitude; if (dist < 1e-4f) return 0f;
        Vector3 rad = q / dist; float gap = dist - r;
        float w = weight * Smooth(0.08f, 0.02f, gap); if (w <= 1e-3f) return 0f;
        Vector3 fdC = (ball - wrist).normalized, acC = (L.digits[3][0].position - L.digits[0][0].position).normalized;
        Vector3 pnC = (Vector3.Cross(fdC, acC) * L.palmSign).normalized;
        Vector3 pnT = -rad, along = Vector3.ProjectOnPlane(fdC, rad).normalized, round = Vector3.Cross(ax, rad).normalized;
        if (Vector3.Dot(round, along) < 0f) round = -round;
        Vector3 fdT = Vector3.Slerp(along, round, across).normalized; fdT = Vector3.ProjectOnPlane(fdT, pnT).normalized;
        Quaternion Q = Quaternion.LookRotation(fdT, -pnT) * Quaternion.Inverse(Quaternion.LookRotation(fdC, -pnC));
        L.c.rotation = Quaternion.Slerp(Quaternion.identity, Q, w) * L.c.rotation;
        float r0 = radius; radius = r;
        Vector3 pn = Vector3.Slerp(pnC, pnT, w).normalized;
        foreach (var ch in L.digits) Wrap(ch, pn, rad, ax, w);
        Wrap(L.thumb, pn, rad, ax, w);
        radius = r0; return w;
    }

    void Wrap(Transform[] chain, Vector3 pn, Vector3 rad, Vector3 ax, float w)
    {
        if (chain == null || chain.Length == 0 || !chain[0]) return;
        float s = 0f;
        for (int i = 0; i < chain.Length; i++)
        {
            var b = chain[i]; if (!b) return;
            Vector3 end = i + 1 < chain.Length && chain[i + 1] ? chain[i + 1].position : b.position + (b.position - chain[Mathf.Max(0, i - 1)].position).normalized * 0.035f;
            if (i + 1 >= chain.Length && i == 0) end = b.position + b.up * 0.04f;
            Vector3 d = (end - b.position); float len = d.magnitude; if (len < 1e-5f) continue; d /= len;
            // the bark's curvature along d: across the trunk 1/r, along it 0
            Vector3 dt = Vector3.ProjectOnPlane(d, pn).normalized; float c = Vector3.Dot(dt, Vector3.Cross(ax, rad));
            float reff = (radius + digitPad) / Mathf.Max(c * c, 0.06f);
            float phi = (s + len * 0.5f) / reff;                          // how far this bone should be turned round
            // turn the bone so it lies on the bark: first flatten it onto the palm plane, then bend it round by phi
            Vector3 want = Quaternion.AngleAxis(phi * Mathf.Rad2Deg, Vector3.Cross(dt, pn)) * dt;
            want = Quaternion.AngleAxis(i == 0 ? 8f : claw * i, Vector3.Cross(dt, pn)) * want;   // press at the knuckle, claw at the tips
            Quaternion R = Quaternion.FromToRotation(d, Vector3.Slerp(d, want, w).normalized);
            b.rotation = R * b.rotation; s += len;
        }
    }

    static void TwoBoneIK(Transform a, Transform b, Transform c, Vector3 T)
    {
        Vector3 A = a.position, B = b.position, C = c.position;
        float la = (B - A).magnitude, lb = (C - B).magnitude; Vector3 AT = T - A; float dt = Mathf.Clamp(AT.magnitude, Mathf.Abs(la - lb) + 1e-3f, (la + lb) * 0.999f);
        Vector3 dir = AT.normalized; Vector3 pole = Vector3.ProjectOnPlane(B - A, dir); if (pole.sqrMagnitude < 1e-8f) pole = Vector3.ProjectOnPlane(Vector3.up, dir);
        pole.Normalize();
        float cosA = (la * la + dt * dt - lb * lb) / (2 * la * dt); float sinA = Mathf.Sqrt(Mathf.Max(0, 1 - cosA * cosA));
        Vector3 Bt = A + dir * (cosA * la) + pole * (sinA * la);
        a.rotation = Quaternion.FromToRotation(B - A, Bt - A) * a.rotation;
        Vector3 C2 = c.position, B2 = b.position; Vector3 Tt = A + dir * dt;
        b.rotation = Quaternion.FromToRotation(C2 - B2, Tt - B2) * b.rotation;
    }
}
