// Runtime corrections on top of baked clips for a quadruped made by the quadruped-walk skill.
// The clips stay plain FK (that is what the FBX holds). After the Animator has posed the skeleton this component
//   1. keeps a planted paw where it landed (foot lock): no sliding while clips blend or the body moves at another speed,
//   2. optionally follows uneven ground (groundMask, raycasts): body height and slope, every paw on the surface,
//   3. turns neck and head towards a target, smoothly (the gaze slides there, it does not snap).
// Legs are solved with two-bone IK (upper + lower bone to the wrist / hock), the paw bone keeps the turn the clip gave it -
// the same split the clips were authored with in Blender.
//
// Add it to the model's root (the object with the Animator). Bones are found by the skill's names:
// hips, neck / neck_b / neck_c, head, arm_left_a / _b / _c / _finger, leg_left_a / _b / _c / _d (and _right_).
// Nothing here depends on the bones' local axes or on the import's axis conversion: only world positions are used.
using System.Collections.Generic;
using UnityEngine;

[DefaultExecutionOrder(10000)]
public class QuadrupedRig : MonoBehaviour
{
    [Header("Travel")]
    [Tooltip("Move this object so that the paws the clip has on the ground stay where they are. A gait authored in place then travels at exactly its own speed, and a blend into a clip that starts somewhere else carries the body there instead of dragging the paws.")]
    public bool rootFromPaws = false;
    [Tooltip("With no paw on the ground: keep the last speed (gaits made in place that have a flight phase) or stand still (actions whose travel is in the clip, like a leap).")]
    public bool keepSpeedInAir = false;
    [Tooltip("Seconds over which the travel speed is evened out. 0 = exactly what the planted paws say, frame by frame. While two gaits blend, which paw counts as down flickers and the raw speed jitters; a little smoothing steadies the body and the foot lock keeps the paws still meanwhile. Keep it 0 for an action whose clip carries its own travel.")]
    public float travelSmoothing = 0f;

    [Header("Paws")]
    [Tooltip("Keep a paw where it landed for as long as the clip has it on the ground.")]
    public bool footLock = true;
    [Tooltip("A paw counts as down when its ball is this far above its standing height or less (share of hip height).")]
    public float plantBelow = 0.015f;
    [Tooltip("...and as lifted again above this (share of hip height).")]
    public float liftAbove = 0.04f;
    [Tooltip("Seconds to let go of a lock once the paw lifts.")]
    public float releaseTime = 0.10f;
    [Tooltip("A lock is dropped when it would pull the paw further than this from where the clip has it (share of leg length).")]
    public float maxPull = 0.35f;
    [Tooltip("How much higher than in the clip a paw is lifted (1 = as the clip). Raise it when the steps are blended short: a third of the stride is also a third of the lift, 2.5 cm, which never counts as lifted - the lock held on and the paw was dragged round the turn.")]
    public float stepLift = 1f;
    [Tooltip("While the body turns, a swinging paw is carried on to where the body will be half a stance later (1 = exactly that, 0 = off). The body then turns from one side of the paw to the other instead of only away from it, and the lock has half as far to pull.")]
    [Range(0f, 1.5f)] public float turnLead = 1f;

    [Header("Turning (a driver sets these every frame)")]
    [Tooltip("Degrees the chest is turned against the hips (+ = clockwise from above). Shared over the three spine bones; the front legs go with the chest. A quadruped turns shoulders first and the hips follow: without this the body turns like a plank.")]
    public float bend = 0f;
    [Tooltip("Degrees the body leans into a turn (+ = to its right). The paws stay where they are.")]
    public float lean = 0f;
    [Tooltip("How far the tail lags behind a turning body: degrees per bone at 100 degrees per second.")]
    public float tailLag = 7f;

    [Header("Ground")]
    [Tooltip("Layers to raycast against. Nothing = flat ground at the root's height.")]
    public LayerMask groundMask = 0;
    [Tooltip("How far above and below the clip's ground the real ground may be (share of hip height).")]
    public float groundRange = 1f;
    [Tooltip("How much of the slope the body takes on: 1 = it lies along it, 0 = it stays level and the legs do it all.")]
    [Range(0f, 1f)] public float slopeShare = 0.9f;
    public float pelvisSpeed = 8f;

    [Header("Gaze")]
    public Transform lookTarget;
    [Range(0f, 1f)] public float lookWeight = 1f;
    [Tooltip("Degrees per second the gaze may turn. Low = it slides to the target.")]
    public float lookSpeed = 120f;
    [Tooltip("Furthest the head may be turned away from where the clip points it, in degrees.")]
    public float lookMaxAngle = 80f;
    [Tooltip("Share of the turn the neck bones take together; the head takes the rest. High = the whole neck bends (and its skin stretches on a big turn), low = mostly the head nods.")]
    [Range(0f, 1f)] public float neckShare = 0.35f;

    public class Leg
    {
        public string name; public Transform upper, lower, paw, toe;
        public float restBall, length; public bool planted; public Vector3 lockPos, pull, letGo; public float release;
        public bool down, wasDown; public Vector3 prevLocal; public float stance = 0.4f, held; public bool front, grounded; public float ground; public Vector3 normal = Vector3.up;
        public bool hasClip; public Vector3 clipLocal; public Quaternion clipPawRot; public float[] low; public int slot = -1;
    }
    public readonly List<Leg> legs = new List<Leg>();
    Transform hips, head; readonly List<Transform> neck = new List<Transform>(), spine = new List<Transform>(), tail = new List<Transform>();
    Quaternion chestTurn = Quaternion.identity; Vector3 chestMove; bool posed, onGround; float bodyLevel, bodyTilt, lookSide, bendRate, lastBend; readonly float[] tailYaw = new float[5];
    Vector3 gazeLocal, gazeDir, facingLocal, lastMove; int gap; float clock, turnRate; Vector3 lastFacing; bool gazeInit; float hipHeight, pelvisOffset; Vector3 up = Vector3.up;
    /// The way the animal faces, level (read from hips to head when bound).
    public Vector3 Facing { get { return transform.TransformDirection(facingLocal).normalized; } }
    public float HipHeight { get { return hipHeight; } }
    /// Called at the end of every Solve, after the gaze: for small head motion that the gaze must not cancel.
    public System.Action<float> afterGaze;
    /// How many paws the clip has on the ground right now (0 = in the air).
    public int PawsDown { get { int n = 0; foreach (var L in legs) if (L.down) n++; return n; } }

    /// How near the planted paws are to the end of their reach if the body turns on this way (sign: + = clockwise from above,
    /// as Transform.Rotate about up): 0 = free, 1 = a lock is at its limit and its paw would be dragged.
    public float TurnStrain(float sign)
    {
        float s = 0f;
        foreach (var L in legs)
        {
            if (!L.planted) continue;
            Vector3 arm = L.toe.position - transform.position; arm -= up * Vector3.Dot(arm, up);
            Vector3 t = Vector3.Cross(up, arm).normalized * Mathf.Sign(sign);                    // the way the turn carries this paw's place in the clip
            s = Mathf.Max(s, -Vector3.Dot(L.pull, t) / (maxPull * L.length));                    // the lock pulls the other way = it lags behind
        }
        return Mathf.Clamp01(s);
    }

    void Awake() { Bind(); }

    Transform Find(string n)
    {
        foreach (var t in GetComponentsInChildren<Transform>(true)) if (t.name == n) return t;
        return null;
    }

    /// Reads the skeleton (Awake does). The pose it is called in does not have to be the rest pose.
    public void Bind()
    {
        legs.Clear(); neck.Clear(); spine.Clear(); tail.Clear(); posed = false; onGround = false; lastBend = bend; bendRate = 0f;
        hips = Find("hips"); head = Find("head");
        foreach (var n in new[] { "neck", "neck_b", "neck_c", "neck_d" }) { var t = Find(n); if (t) neck.Add(t); }
        foreach (var n in new[] { "spine_a", "spine_b", "spine_c" }) { var t = Find(n); if (t) spine.Add(t); }
        foreach (var n in new[] { "tail_a", "tail_b", "tail_c", "tail_d", "tail_e" }) { var t = Find(n); if (t) tail.Add(t); }
        up = transform.up;
        hipHeight = hips ? Mathf.Max(1e-4f, Vector3.Dot(hips.position - transform.position, up)) : 1f;
        foreach (var side in new[] { "left", "right" })
        {
            AddLeg("arm_" + side, "_a", "_b", "_c", "_finger");
            AddLeg("leg_" + side, "_a", "_b", "_c", "_d");
        }
        // a pair of legs shares its standing height: at least one of the two is usually on the ground
        foreach (var kind in new[] { "arm_", "leg_" })
        {
            float m = float.MaxValue;
            foreach (var L in legs) if (L.name.StartsWith(kind)) m = Mathf.Min(m, L.restBall);
            foreach (var L in legs) if (L.name.StartsWith(kind)) L.restBall = m;
        }
        if (head && hips)
        {
            Vector3 f = head.position - hips.position; f -= up * Vector3.Dot(f, up);       // the way the animal faces, level
            gazeLocal = head.InverseTransformDirection(f.normalized); gazeInit = false;
            facingLocal = transform.InverseTransformDirection(f.normalized);
        }
    }

    void AddLeg(string limb, string a, string b, string c, string d)
    {
        var L = new Leg { name = limb, upper = Find(limb + a), lower = Find(limb + b), paw = Find(limb + c), toe = Find(limb + d) };
        if (!L.upper || !L.lower || !L.paw || !L.toe) return;
        L.restBall = Vector3.Dot(L.toe.position - transform.position, up);
        L.length = Vector3.Distance(L.upper.position, L.lower.position) + Vector3.Distance(L.lower.position, L.paw.position);
        L.front = limb.StartsWith("arm"); legs.Add(L);
    }

    void LateUpdate() { Solve(Time.deltaTime); }

    /// Call this BEFORE anything is added on top of the Animator's pose (an idle sway, a breath, a hit reaction), every
    /// frame it is added. The rig then knows where the clip itself has the paws and keeps them there: whatever is
    /// layered on moves the body over the paws, not the paws. Without it, a breath that tips the chest by one degree
    /// lifts the front paws a centimetre and a half off the ground and sets them down again.
    public void BeginOverlay()
    {
        if (posed) return; posed = true; up = transform.up;
        // The bend belongs to the pose itself, not to the overlay: the front paws step where the turned chest takes them.
        chestTurn = Quaternion.identity; chestMove = Vector3.zero;
        if (spine.Count > 0 && Mathf.Abs(bend) > 1e-3f)
        {
            Transform c = spine[spine.Count - 1]; Vector3 p0 = transform.InverseTransformPoint(c.position);
            foreach (var b in spine) b.rotation = Quaternion.AngleAxis(bend / spine.Count, up) * b.rotation;
            chestTurn = Quaternion.AngleAxis(bend, Vector3.up); chestMove = transform.InverseTransformPoint(c.position) - chestTurn * p0;
        }
        foreach (var L in legs) { L.hasClip = true; L.clipLocal = transform.InverseTransformPoint(L.toe.position); L.clipPawRot = L.paw.rotation; }
        // From here on it is overlay: the body leans over paws that stay.
        if (hips && Mathf.Abs(lean) > 1e-3f)
        {
            Quaternion q = Quaternion.AngleAxis(-lean, Facing); hips.position = transform.position + q * (hips.position - transform.position); hips.rotation = q * hips.rotation;
        }
        for (int i = 0; i < tail.Count && i < tailYaw.Length; i++) if (Mathf.Abs(tailYaw[i]) > 1e-3f) tail[i].rotation = Quaternion.AngleAxis(tailYaw[i], up) * tail[i].rotation;
    }

    float GroundAt(Vector3 p, float rootY, out Vector3 normal)
    {
        float r = groundRange * hipHeight; p += up * (rootY + r - Vector3.Dot(p, up)); normal = up;
        if (!Physics.Raycast(p, -up, out RaycastHit hit, 2f * r, groundMask, QueryTriggerInteraction.Ignore)) return rootY;
        normal = hit.normal; return Vector3.Dot(hit.point, up);
    }

    /// One correction pass over the pose the Animator (or SampleAnimation) has just written.
    public void Solve(float dt)
    {
        if (legs.Count == 0 && !head) return;
        BeginOverlay(); posed = false; up = transform.up; clock += dt;
        Vector3 face = transform.forward;                                                       // how fast the body is being turned, degrees per second, evened out
        if (lastFacing != Vector3.zero && dt > 0f) turnRate = Mathf.Lerp(turnRate, Vector3.SignedAngle(lastFacing, face, up) / dt, 1f - Mathf.Exp(-dt / 0.1f));
        lastFacing = face;
        if (dt > 0f) bendRate = Mathf.Lerp(bendRate, (bend - lastBend) / dt, 1f - Mathf.Exp(-dt / 0.1f)); lastBend = bend;
        for (int i = 0; i < tailYaw.Length; i++)                                                // each tail bone follows the one before it, later
            tailYaw[i] = Mathf.Lerp(tailYaw[i], i == 0 ? Mathf.Clamp(-turnRate * tailLag * 0.01f, -14f, 14f) : tailYaw[i - 1], 1f - Mathf.Exp(-dt / 0.09f));

        // 0. travel: the body goes forward by what the planted paws go back in the clip
        Vector3 sum = Vector3.zero; int cnt = 0;
        foreach (var L in legs)
        {
            Vector3 clipToe = L.hasClip ? transform.TransformPoint(L.clipLocal) : L.toe.position;      // where the clip has it, overlay or not
            float hb0 = Vector3.Dot(clipToe - transform.position, up);
            // The standing height is the lowest the ball has been in the last 2.5 seconds. Remembered for ever, one dip
            // poisoned it: in the pounce's landing the paw tips and its ball goes 0.8 cm under the ground, and after
            // that the paw's normal standing height counted as "lifted" and the foot lock never took it again. (Letting
            // the value creep up instead made paws count as down a centimetre early at the end of every swing, and
            // lock while they were still travelling.) Every gait puts every paw down within that time.
            if (L.low == null) { L.low = new float[25]; for (int b = 0; b < 25; b++) L.low[b] = hb0; }
            int slot = (int)(clock * 10f) % 25;
            if (slot != L.slot) { L.slot = slot; L.low[slot] = hb0; } else if (hb0 < L.low[slot]) L.low[slot] = hb0;
            float m = L.low[0]; for (int b = 1; b < 25; b++) if (L.low[b] < m) m = L.low[b];
            L.restBall = m;
            float h0 = (hb0 - L.restBall) * stepLift;
            if (!L.down && h0 < plantBelow * hipHeight) L.down = true; else if (L.down && h0 > liftAbove * hipHeight) L.down = false;
            // The step the GAIT makes, seen in the chest's own frame for the front legs: a chest that is being turned sweeps
            // its paws sideways, and counting that as travel pushed the whole body the other way.
            Vector3 loc = transform.InverseTransformPoint(clipToe); if (L.front) loc = Quaternion.Inverse(chestTurn) * (loc - chestMove);
            if (L.down && L.wasDown) { sum += transform.TransformVector(L.front ? chestTurn * (loc - L.prevLocal) : loc - L.prevLocal); cnt++; }
            L.prevLocal = loc; L.wasDown = L.down;
        }
        if (rootFromPaws)
        {
            // One frame with no paw counted down is bridged with the last step: while clips blend there are such
            // single frames (one paw just lifted, the next not yet low enough), and standing still for one of them
            // showed as a 6 cm hitch of the body.
            gap = cnt > 0 ? 0 : gap + 1;
            Vector3 move = cnt > 0 ? -sum / cnt : ((keepSpeedInAir || gap == 1) ? lastMove : Vector3.zero);
            if (travelSmoothing > 1e-4f && dt > 0f) move = Vector3.Lerp(lastMove, move, 1f - Mathf.Exp(-dt / travelSmoothing));
            move -= up * Vector3.Dot(move, up); transform.position += move; lastMove = move;
        }
        float rootY = Vector3.Dot(transform.position, up);

        // 1. uneven ground: the body goes up, down and along the slope with it
        var ground = new float[legs.Count]; bool uneven = groundMask.value != 0;                 // ground under each paw, above the root's level
        if (uneven)
        {
            // The slope is read under two places of the body, not under the paws: those swing, and the body would nod with them.
            Vector3 f = Facing, side = Vector3.Cross(up, f), o = transform.position; float lf = 0.55f * hipHeight, lr = 0.45f * hipHeight, w = 0.12f * hipHeight;
            float hf = 0.5f * (GroundAt(o + f * lf + side * w, rootY, out _) + GroundAt(o + f * lf - side * w, rootY, out _)), hr = 0.5f * (GroundAt(o - f * lr + side * w, rootY, out _) + GroundAt(o - f * lr - side * w, rootY, out _));
            float level = Mathf.Lerp(hr, hf, lr / (lf + lr)), tilt = Mathf.Atan2(hf - hr, lf + lr) * Mathf.Rad2Deg;
            if (!onGround) { bodyLevel = level; bodyTilt = tilt; onGround = true; }
            bodyLevel = Mathf.Lerp(bodyLevel, level, 1f - Mathf.Exp(-dt / 0.07f)); bodyTilt = Mathf.Lerp(bodyTilt, tilt, 1f - Mathf.Exp(-dt / 0.10f));
            transform.position += up * (bodyLevel - rootY); rootY = bodyLevel;
            float lowest = 0f, tan = Mathf.Tan(bodyTilt * Mathf.Deg2Rad);
            for (int i = 0; i < legs.Count; i++)
            {
                var L = legs[i]; Vector3 p = transform.TransformPoint(L.clipLocal) + L.pull, nrm; float g = GroundAt(p, rootY, out nrm);
                L.ground = L.grounded ? Mathf.MoveTowards(L.ground, g, 5f * hipHeight * dt) : g; L.normal = L.grounded ? Vector3.Slerp(L.normal, nrm, 1f - Mathf.Exp(-dt / 0.06f)) : nrm; L.grounded = true;   // over an edge: quickly, not at once
                ground[i] = L.ground - rootY;
                if (L.planted) lowest = Mathf.Min(lowest, ground[i] - tan * Vector3.Dot(p - transform.position, f));      // deeper than the slope the body lies along
            }
            // 2. tipped about its own height, so it stays over the paws (about the ground it would hang back uphill), and
            // lowered by what the deepest planted paw needs, so no leg has to stretch
            pelvisOffset = Mathf.Lerp(pelvisOffset, lowest, 1f - Mathf.Exp(-pelvisSpeed * dt));
            if (hips)
            {
                Vector3 c = transform.position + up * Vector3.Dot(hips.position - transform.position, up); Quaternion q = Quaternion.AngleAxis(-bodyTilt * slopeShare, side);   // its height NOW: seated it is a tenth of standing
                hips.position = c + q * (hips.position - c) + up * pelvisOffset; hips.rotation = q * hips.rotation;
            }
        }
        else { onGround = false; pelvisOffset = 0f; }

        // 3. paws
        for (int i = 0; i < legs.Count; i++)
        {
            var L = legs[i]; Quaternion pawRot = L.clipPawRot; Vector3 refBall = transform.TransformPoint(L.clipLocal); L.hasClip = false;
            float hb = Vector3.Dot(refBall - transform.position, up);
            // (The standing height of each paw is learnt from the clips, above. The model's default pose cannot be trusted
            // for it: an FBX with one take stands in that take's first frame, where two paws of a trot are in the air.)
            float h = (hb - L.restBall) * stepLift;                                                           // height in the clip's own terms
            Vector3 want = refBall + up * ground[i];                           // the clip's paw, on the real ground
            if (stepLift != 1f) want += up * (h - h / stepLift);                                 // stepping higher than the clip
            if (footLock)
            {
                Vector3 arm = want - transform.position; arm -= up * Vector3.Dot(arm, up);
                Vector3 lead = Quaternion.AngleAxis(Mathf.Clamp((turnRate + (L.front ? bendRate : 0f)) * 0.5f * L.stance * turnLead, -25f, 25f), up) * arm - arm;
                if (!L.planted && h < plantBelow * hipHeight) { L.planted = true; L.lockPos = want + L.pull; L.held = 0f; }   // where the paw IS, lead and all
                else if (L.planted && h > liftAbove * hipHeight) { L.planted = false; L.release = 1f; L.letGo = L.pull; L.stance = Mathf.Clamp(L.held, 0.2f, 0.8f); }
                if (L.planted)
                {
                    L.held += dt;
                    Vector3 pull = L.lockPos - want; pull -= up * Vector3.Dot(pull, up);        // hold it sideways and fore-aft; height follows the ground
                    // Too far (the body turned or was pushed a long way over this paw): the lock gives, the paw drags along
                    // at the limit. Dropping the lock instead made the paw jump by the whole limit in one frame.
                    if (pull.magnitude > maxPull * L.length) { pull = pull.normalized * (maxPull * L.length); L.lockPos = want + pull; }
                    L.pull = pull;
                }
                else if (L.release > 0f)
                {
                    L.release = Mathf.Max(0f, L.release - dt / Mathf.Max(1e-4f, releaseTime));
                    L.pull = Vector3.Lerp(lead, L.letGo, L.release * L.release * (3f - 2f * L.release));   // eased over to the clip's own path (and the lead)
                }
                else L.pull = lead;
            }
            else { L.planted = false; L.pull = Vector3.zero; }
            // the sole lies along the ground while the paw is down, and lets go of it as it lifts
            if (uneven) pawRot = Quaternion.Slerp(Quaternion.identity, Quaternion.FromToRotation(up, L.normal), 1f - Mathf.Clamp01(h / (0.12f * hipHeight))) * pawRot;
            // The wrist goes to where the ball of the paw comes out right AFTER the paw has been given its own turn back.
            // (Moving the wrist by the ball's error was only right while nothing had tipped the body.)
            Vector3 ballFromWrist = pawRot * Quaternion.Inverse(L.paw.rotation) * (L.toe.position - L.paw.position);
            TwoBone(L.upper, L.lower, L.paw, want + L.pull - ballFromWrist);
            L.paw.rotation = pawRot;                                                            // the paw keeps the turn the clip gave it
        }

        // 4. gaze
        if (head && lookTarget && lookWeight > 0f)
        {
            Vector3 clipDir = head.TransformDirection(gazeLocal);
            Vector3 want = (lookTarget.position - head.position).normalized;
            // Round the side, never over the back: towards a target behind it the shortest turn goes through the sky or the
            // ground, and the head just stayed straight. Nearly straight behind it keeps to the side it has begun with.
            Vector3 cl = clipDir - up * Vector3.Dot(clipDir, up), wl = want - up * Vector3.Dot(want, up);
            if (cl.sqrMagnitude > 1e-4f && wl.sqrMagnitude > 1e-4f)
            {
                float yaw = Vector3.SignedAngle(cl, wl, up), side = Mathf.Abs(bend) > 2f ? Mathf.Sign(bend) : lookSide;
                if (Mathf.Abs(yaw) > 130f && side != 0f) yaw = Mathf.Abs(yaw) * side; lookSide = Mathf.Sign(yaw);
                float pc = Mathf.Asin(Mathf.Clamp(Vector3.Dot(clipDir, up), -1f, 1f)) * Mathf.Rad2Deg, pw = Mathf.Asin(Mathf.Clamp(Vector3.Dot(want, up), -1f, 1f)) * Mathf.Rad2Deg;
                yaw = Mathf.Clamp(yaw, -lookMaxAngle, lookMaxAngle); float pit = pc + Mathf.Clamp(pw - pc, -lookMaxAngle, lookMaxAngle);
                Vector3 flat = Quaternion.AngleAxis(yaw, up) * cl.normalized; want = flat * Mathf.Cos(pit * Mathf.Deg2Rad) + up * Mathf.Sin(pit * Mathf.Deg2Rad);
            }
            want = Vector3.RotateTowards(clipDir, want, lookMaxAngle * Mathf.Deg2Rad, 0f);
            want = Vector3.Slerp(clipDir, want, lookWeight);
            if (!gazeInit) { gazeDir = clipDir; gazeInit = true; }
            gazeDir = Vector3.RotateTowards(gazeDir, want, lookSpeed * Mathf.Deg2Rad * dt, 0f);
            // looking sideways the whole neck curves; looking down mostly the head nods (a neck bent far down stretches its skin)
            Vector3 ax = Vector3.Cross(head.TransformDirection(gazeLocal), gazeDir); float share = Mathf.Lerp(neckShare, Mathf.Max(neckShare, 0.65f), ax.sqrMagnitude > 1e-6f ? Mathf.Abs(Vector3.Dot(ax.normalized, up)) : 0f);
            int n = neck.Count + 1;
            for (int i = 0; i < n; i++)                                                         // each neck bone takes its share, the head the rest
            {
                Transform b = i < neck.Count ? neck[i] : head;
                Quaternion rest = Quaternion.FromToRotation(head.TransformDirection(gazeLocal), gazeDir);
                float mine = i < neck.Count ? share / neck.Count : 1f - share, left = (neck.Count - Mathf.Min(i, neck.Count)) * (share / Mathf.Max(1, neck.Count)) + (1f - share);
                b.rotation = Quaternion.Slerp(Quaternion.identity, rest, left > 1e-5f ? Mathf.Clamp01(mine / left) : 1f) * b.rotation;
            }
        }
        else gazeInit = false;
        if (afterGaze != null) afterGaze(dt);
    }

    /// Two-bone IK that keeps the side the joint bends to: puts `end` on `target` by turning `upper` and `lower` only.
    public static void TwoBone(Transform upper, Transform lower, Transform end, Vector3 target)
    {
        Vector3 U = upper.position, M = lower.position, E = end.position;
        float a = Vector3.Distance(U, M), b = Vector3.Distance(M, E);
        Vector3 toT = target - U; float d = Mathf.Clamp(toT.magnitude, Mathf.Abs(a - b) + 1e-4f, a + b - 1e-4f);
        Vector3 dir = toT.sqrMagnitude > 1e-12f ? toT.normalized : (E - U).normalized;
        Vector3 ue = (E - U).normalized, bend = (M - U) - ue * Vector3.Dot(M - U, ue);          // which way the elbow / knee points now
        if (bend.sqrMagnitude < 1e-10f) bend = Vector3.Cross(ue, Vector3.Cross(Vector3.up, ue));
        bend = Quaternion.FromToRotation(ue, dir) * bend; bend = (bend - dir * Vector3.Dot(bend, dir)).normalized;
        float x = (a * a - b * b + d * d) / (2f * d), hh = Mathf.Sqrt(Mathf.Max(0f, a * a - x * x));
        Vector3 mid = U + dir * x + bend * hh;
        upper.rotation = Quaternion.FromToRotation(M - U, mid - U) * upper.rotation;
        lower.rotation = Quaternion.FromToRotation(end.position - lower.position, (U + dir * d) - lower.position) * lower.rotation;
    }
}
