using System.Collections.Generic;
using UnityEngine;

// Secondary motion on top of the clip: the body has weight.
//   hips    - a spring that lags behind the root's acceleration (starts, stops, landings sink in and settle)
//   spine   - follow-through: the chest trails turns and leans with speed changes
//   head    - steadied: it keeps some of its last world rotation, so the gaze bobs less than the body
//   tail    - a verlet chain: mass, gravity, inertia, a spring back to the clip's pose (stiff at the root, loose at the tip),
//             fixed segment lengths, kept above the ground
// Call Apply(dt) right after the clip is sampled and BEFORE paws are placed (QuadrupedRig.Solve / MonkeyTrunkGrip.Apply),
// so the paws stay where they are and only the body moves over them. Uses world positions only (no bone-axis assumptions).
public class MonkeyBodyDynamics : MonoBehaviour
{
    [Header("Hips spring")]
    public float hipStiffness = 40f, hipDamping = 5.5f, hipGain = 0.03f, hipMax = 0.08f;
    [Header("Spine follow-through")]
    public float spineTurnLag = 0.2f, spineTurnMax = 22f, spineAccelLean = 5f, spineLeanMax = 14f;
    [Header("Head")]
    [Range(0, 1)] public float headSteady = 0.6f; public float headLag = 0.1f;
    [Header("Tail")]
    [Tooltip("Spring back to the clip's tail pose, per second: at the base and at the tip.")]
    public float tailStiffBase = 30f, tailStiffTip = 3f;
    [Range(0.8f, 1f)] public float tailDamping = 0.94f;
    public float tailGravity = 4f, tailRadius = 0.06f;   // tail thickness + fur
    public LayerMask tailGroundMask = ~0;
    [Header("Step weight (each paw that lands)")]
    public float stepDip = 0.35f, stepRoll = 40f, rollStiffness = 60f, rollDamping = 9f, rollMax = 7f;
    [Range(0, 1)] public float weight = 1f;

    Transform hips, head; readonly List<Transform> spine = new List<Transform>(), tail = new List<Transform>();
    Vector3 lastPos, vel, hipOff, hipVel; Quaternion lastRot; bool init; float turnSm, leanSm;
    Quaternion headSm; Vector3[] tp, tpPrev; float[] tLen; Vector3 tipLocal;
    Transform[] paws; float[] pawMin; bool[] pawDown; float hipRoll, hipRollV, chestRoll, chestRollV;

    Transform Find(string n) { foreach (var t in GetComponentsInChildren<Transform>(true)) if (t.name == n) return t; return null; }

    void Bind()
    {
        hips = Find("hips"); head = Find("head"); spine.Clear(); tail.Clear();
        foreach (var n in new[] { "spine_a", "spine_b", "spine_c" }) { var t = Find(n); if (t) spine.Add(t); }
        foreach (var n in new[] { "tail_a", "tail_b", "tail_c", "tail_d", "tail_e", "tail_f" }) { var t = Find(n); if (t) tail.Add(t); }
        int nt = tail.Count; tp = new Vector3[nt + 1]; tpPrev = new Vector3[nt + 1]; tLen = new float[nt];
        if (nt >= 2) tipLocal = tail[nt - 1].InverseTransformPoint(tail[nt - 1].position + (tail[nt - 1].position - tail[nt - 2].position));
        paws = new[] { Find("arm_left_finger"), Find("arm_right_finger"), Find("leg_left_d"), Find("leg_right_d") };
        pawMin = new float[4]; pawDown = new bool[4]; for (int i = 0; i < 4; i++) pawMin[i] = float.MaxValue;
    }

    public void ResetState() { init = false; }
    public void Kick(Vector3 hipVelocity) { hipVel += hipVelocity; }   // a landing: the hips are pushed, the spring settles them

    public void Apply(float dt)
    {
        if (hips == null) Bind();
        if (dt <= 0f || weight <= 0f) return;
        Vector3 pos = transform.position; Quaternion rot = transform.rotation;
        if (!init || (pos - lastPos).magnitude > 1.0f)   // first frame or a teleport: start at rest
        {
            init = true; lastPos = pos; lastRot = rot; vel = Vector3.zero; hipOff = hipVel = Vector3.zero; turnSm = leanSm = 0f;
            if (head) headSm = head.rotation; ResetTail();
            return;
        }
        Vector3 v = (pos - lastPos) / dt; Vector3 acc = Vector3.ClampMagnitude((v - vel) / dt, 25f);
        vel = Vector3.Lerp(vel, v, 1f - Mathf.Exp(-dt / 0.05f));
        float yawRate = Vector3.SignedAngle(lastRot * Vector3.forward, rot * Vector3.forward, Vector3.up) / dt;
        lastPos = pos; lastRot = rot;

        // hips: spring pulled opposite the acceleration (inertia)
        Vector3 f = -hipStiffness * hipOff - hipDamping * hipVel - acc * hipGain * hipStiffness;
        hipVel += f * dt; hipOff += hipVel * dt; hipOff = Vector3.ClampMagnitude(hipOff, hipMax);
        // step weight: a paw that lands (its height over the root reaches its low point) kicks the hips down and rolls
        // the hips (hind paw) or the chest (front paw) towards that side, through springs
        Vector3 rUp = transform.up;
        for (int i = 0; i < 4; i++)
        {
            if (!paws[i]) continue;
            float h = Vector3.Dot(paws[i].position - transform.position, rUp);
            pawMin[i] = Mathf.Min(pawMin[i] + dt * 0.02f, h);                 // slowly forgets, follows changes of pose
            bool down = h < pawMin[i] + 0.015f;
            if (down && !pawDown[i])
            {
                hipVel += -rUp * stepDip * (i < 2 ? 0.6f : 1f);
                float side = Vector3.Dot(paws[i].position - transform.position, transform.TransformDirection(Vector3.forward)) > 0 ? 1f : -1f;
                if (i < 2) chestRollV += side * stepRoll; else hipRollV += side * stepRoll;
            }
            pawDown[i] = down;
        }
        hipRollV += (-rollStiffness * hipRoll - rollDamping * hipRollV) * dt; hipRoll = Mathf.Clamp(hipRoll + hipRollV * dt, -rollMax, rollMax);
        chestRollV += (-rollStiffness * chestRoll - rollDamping * chestRollV) * dt; chestRoll = Mathf.Clamp(chestRoll + chestRollV * dt, -rollMax, rollMax);
        Vector3 bodyFwd = transform.TransformDirection(Vector3.left);
        if (hips) hips.rotation = Quaternion.AngleAxis(hipRoll * weight, bodyFwd) * hips.rotation;
        if (spine.Count > 0) { var ch = spine[spine.Count - 1]; ch.rotation = Quaternion.AngleAxis((chestRoll - hipRoll) * weight, bodyFwd) * ch.rotation; }
        if (hips) hips.position += hipOff * weight;

        // spine: chest trails the turn, leans back when speeding up, forward when braking
        Vector3 up = transform.up, fwd = Vector3.ProjectOnPlane(vel.sqrMagnitude > 0.01f ? vel : transform.TransformDirection(Vector3.left), up).normalized;
        float turnT = Mathf.Clamp(-yawRate * spineTurnLag, -spineTurnMax, spineTurnMax);
        float leanT = Mathf.Clamp(-Vector3.Dot(acc, fwd) * spineAccelLean, -spineLeanMax, spineLeanMax);
        turnSm = Mathf.Lerp(turnSm, turnT, 1f - Mathf.Exp(-dt / 0.12f)); leanSm = Mathf.Lerp(leanSm, leanT, 1f - Mathf.Exp(-dt / 0.15f));
        if (spine.Count > 0 && fwd.sqrMagnitude > 0.5f)
        {
            Vector3 side = Vector3.Cross(up, fwd);
            for (int i = 0; i < spine.Count; i++)
            {
                float k = (i + 1f) / spine.Count * weight / spine.Count * 2f;
                spine[i].rotation = Quaternion.AngleAxis(turnSm * k, up) * Quaternion.AngleAxis(leanSm * k, side) * spine[i].rotation;
            }
        }

        // head: low-passed world rotation, blended in
        if (head)
        {
            headSm = Quaternion.Slerp(headSm, head.rotation, 1f - Mathf.Exp(-dt / Mathf.Max(headLag, 1e-3f)));
            head.rotation = Quaternion.Slerp(head.rotation, headSm, headSteady * weight);
        }

    }

    // lowest clearance of the tail over the ground this frame (for tests)
    public float TailClearance()
    {
        float m = float.MaxValue; if (tail.Count < 2) return m;
        for (int i = 1; i <= tail.Count; i++)
            for (int q = 0; q < 3; q++)
            {
                Vector3 at = Vector3.Lerp(TailJoint(i - 1), TailJoint(i), q / 2f);
                if (Physics.Raycast(at + Vector3.up * 0.4f, Vector3.down, out var h, 1.5f, tailGroundMask, QueryTriggerInteraction.Ignore)) m = Mathf.Min(m, at.y - h.point.y);
            }
        return m;
    }

    Vector3 TailJoint(int i) { return i < tail.Count ? tail[i].position : tail[tail.Count - 1].TransformPoint(tipLocal); }

    void ResetTail()
    {
        if (tail.Count < 2) return;
        for (int i = 0; i <= tail.Count; i++) tp[i] = tpPrev[i] = TailJoint(i);
        for (int i = 0; i < tail.Count; i++) tLen[i] = Vector3.Distance(TailJoint(i), TailJoint(i + 1));
    }

    // call LAST, after paws are placed (QuadrupedRig / MonkeyTrunkGrip move the body, and the tail base with it)
    public void TailStep(float dt)
    {
        if (hips == null) Bind(); int n = tail.Count; if (n < 2 || dt <= 0f || !init) return;
        var target = new Vector3[n + 1]; for (int i = 0; i <= n; i++) target[i] = TailJoint(i);   // the clip's pose (after the body moved)
        tp[0] = tpPrev[0] = target[0];                                                            // the base rides with the hips
        float damp = Mathf.Pow(tailDamping, dt * 60f);
        for (int i = 1; i <= n; i++)
        {
            Vector3 v = (tp[i] - tpPrev[i]) * damp; tpPrev[i] = tp[i];
            tp[i] += v + Vector3.down * tailGravity * dt * dt;
            float k = Mathf.Lerp(tailStiffBase, tailStiffTip, (i - 1f) / (n - 1f));
            tp[i] = Vector3.Lerp(tp[i], target[i], 1f - Mathf.Exp(-k * dt));
        }
        for (int it = 0; it < 3; it++)
            for (int i = 1; i <= n; i++)
            {
                Vector3 d = tp[i] - tp[i - 1]; float m = d.magnitude; if (m > 1e-5f) tp[i] = tp[i - 1] + d / m * tLen[i - 1];
                // never through the ground: a ray down at the joint and at the middle of its segment, cast from above the
                // clip's own (always clear) height so a joint already inside a rock still sees the rock's top
                float top = Mathf.Max(tp[i].y, target[i].y) + 0.5f;
                for (int q = 0; q < 2; q++)
                {
                    Vector3 at = q == 0 ? tp[i] : (tp[i] + tp[i - 1]) * 0.5f;
                    if (Physics.Raycast(new Vector3(at.x, top, at.z), Vector3.down, out var h, top - at.y + tailRadius + 0.5f, tailGroundMask, QueryTriggerInteraction.Ignore))
                    {
                        float lift = h.point.y + tailRadius - at.y;
                        if (lift > 0f) tp[i].y += q == 0 ? lift : lift * 2f;   // lifting the joint by twice lifts the middle by once
                    }
                }
            }
        // bones follow the chain
        for (int i = 0; i < n; i++)
        {
            Vector3 cur = TailJoint(i + 1) - tail[i].position, want = tp[i + 1] - tail[i].position;
            if (cur.sqrMagnitude > 1e-8f && want.sqrMagnitude > 1e-8f)
                tail[i].rotation = Quaternion.Slerp(Quaternion.identity, Quaternion.FromToRotation(cur, want), weight) * tail[i].rotation;
        }
    }
}
