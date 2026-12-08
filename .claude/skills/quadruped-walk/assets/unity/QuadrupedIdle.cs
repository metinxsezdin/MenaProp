// Life in a standing animal, with no clip: breathing, weight shifting from side to side, a swaying tail, and a head
// that looks around when it has nothing to look at. All of it is small turns added on top of whatever pose the Animator
// wrote, in the model's own up / side / forward directions, so it needs no knowledge of the bones' local axes.
// It runs before QuadrupedRig: the pelvis shifts, the rig's foot lock keeps the paws where they stand.
// There are no ear bones in the skill's skeleton, so the ears do not move.
using System.Collections.Generic;
using UnityEngine;

[DefaultExecutionOrder(9000)]
public class QuadrupedIdle : MonoBehaviour
{
    public QuadrupedRig rig;
    [Range(0f, 1f)] public float weight = 1f;
    [Tooltip("Seconds for the weight to fade in or out (set `weight`, the fade follows).")]
    public float fade = 0.5f;
    [Header("Breathing")]
    public float breathSeconds = 2.6f; public float breathDegrees = 1.3f;
    [Header("Weight shift")]
    public float shiftSeconds = 7f; [Tooltip("Share of hip height the pelvis moves to each side.")] public float shiftAmount = 0.018f; public float shiftRoll = 1.6f;
    [Tooltip("Scales the weight shift: 1 standing; a sitting animal's rump is on the ground and should hardly slide (0.25).")]
    public float shiftScale = 1f;
    [Header("Tail")]
    public float tailSeconds = 3.4f; public float tailDegrees = 5f;
    [Header("Head")]
    [Tooltip("How lively the head is, 0..1. Raise it when the animal sits or waits; keep it low while it works.")]
    [Range(0f, 1f)] public float liveliness = 0.3f;
    [Tooltip("Looking around. With a look target on the rig these are glances away from it, and it looks back.")]
    public float lookYaw = 30f; public float lookPitch = 9f; public float lookSeconds = 5f;
    [Tooltip("The head tipped to one side and held there a while, as a fox does when it listens.")]
    public float tiltDegrees = 13f;
    [Tooltip("Every so often it shakes its head: seconds between (roughly), and how far.")]
    public float shakeEvery = 9f; public float shakeDegrees = 17f;

    Transform hips, spineB, spineC, head; readonly List<Transform> neck = new List<Transform>(), tail = new List<Transform>();
    float w, t, seed, live, nextShake = 4f, shakeT = -1f;

    void Awake() { Bind(); }
    Transform Find(string n) { foreach (var x in GetComponentsInChildren<Transform>(true)) if (x.name == n) return x; return null; }
    public void Bind()
    {
        if (!rig) rig = GetComponent<QuadrupedRig>();
        hips = Find("hips"); spineB = Find("spine_b"); spineC = Find("spine_c"); head = Find("head"); neck.Clear(); tail.Clear();
        foreach (var n in new[] { "neck", "neck_b", "neck_c", "neck_d" }) { var x = Find(n); if (x) neck.Add(x); }
        foreach (var n in new[] { "tail_a", "tail_b", "tail_c", "tail_d", "tail_e" }) { var x = Find(n); if (x) tail.Add(x); }
        seed = Mathf.Abs(name.GetHashCode() % 97) * 0.37f;                    // two animals do not sway in step
        if (rig) { rig.afterGaze -= Head; rig.afterGaze += Head; }
    }

    void LateUpdate() { Apply(Time.deltaTime); }

    static void Turn(Transform b, float deg, Vector3 axis) { if (b && Mathf.Abs(deg) > 1e-4f) b.rotation = Quaternion.AngleAxis(deg, axis) * b.rotation; }

    /// Adds the idle motion to the pose that is there now. Call before QuadrupedRig.Solve.
    public void Apply(float dt)
    {
        if (!rig || !hips) return;
        w = Mathf.MoveTowards(w, weight, dt / Mathf.Max(1e-3f, fade)); t += dt;
        if (w <= 0f) return;
        rig.BeginOverlay();                                                                                // the paws stay where the clip has them
        Vector3 up = transform.up, fwd = rig.Facing, side = Vector3.Cross(up, fwd); float hip = rig.HipHeight, s = w * w * (3f - 2f * w);

        // breathing: the chest lifts a little and settles, the neck gives the other way so the head stays put
        float br = Mathf.Sin(t * 2f * Mathf.PI / breathSeconds); br = br > 0f ? br : br * 0.6f;            // in a little quicker than out
        Turn(spineB, -breathDegrees * 0.5f * br * s, side); Turn(spineC, -breathDegrees * br * s, side);
        if (neck.Count > 0) Turn(neck[0], breathDegrees * 1.2f * br * s, side);

        // weight from one side to the other, slowly and not evenly: the pelvis slides over the paws and tips a little
        float sh = (Mathf.PerlinNoise(t / shiftSeconds, seed) - 0.5f) * 2f + 0.35f * Mathf.Sin(t * 2f * Mathf.PI / (shiftSeconds * 1.7f));
        sh *= shiftScale;
        hips.position += side * (sh * shiftAmount * hip * s); Turn(hips, sh * shiftRoll * s, fwd);
        Turn(spineB, -sh * shiftRoll * 0.6f * s, fwd);                                                     // the chest stays level over it

        // tail: a slow sway that travels down it, with the odd bigger swish
        float swish = Mathf.Pow(Mathf.PerlinNoise(t * 0.23f, seed + 5f), 3f) * 2.2f;
        for (int i = 0; i < tail.Count; i++)
        {
            float ph = t * 2f * Mathf.PI / tailSeconds - i * 0.55f;
            Turn(tail[i], tailDegrees * (0.5f + 0.35f * i) * (1f + swish) * Mathf.Sin(ph) * s, up);
            Turn(tail[i], tailDegrees * 0.25f * Mathf.Sin(ph * 0.5f + 1.3f) * s, side);
        }

    }

    // The head, after the rig has aimed it: what is added here is not cancelled by the gaze.
    void Head(float dt)
    {
        if (w <= 0f || !head || !rig) return;
        live = Mathf.MoveTowards(live, liveliness, dt / 0.6f); float s = w * w * (3f - 2f * w) * live;
        if (s <= 0f) return;
        Vector3 up = transform.up, fwd = rig.Facing, side = Vector3.Cross(up, fwd);
        bool free = !rig.lookTarget || rig.lookWeight <= 0f;
        // looking around. With a target: most of the time on it, now and then a glance away and back
        float gate = free ? 1f : Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(0.52f, 0.68f, Mathf.PerlinNoise(t * 0.17f, seed + 31f)));
        float yaw = (Mathf.PerlinNoise(t / lookSeconds, seed + 11f) - 0.5f) * 2.4f * lookYaw * gate, pit = (Mathf.PerlinNoise(t / (lookSeconds * 0.8f), seed + 23f) - 0.5f) * 2.4f * lookPitch * gate;
        // the listening tilt: the noise is squared off so the head goes over, STAYS, and comes back
        float tn = (Mathf.PerlinNoise(t * 0.21f, seed + 47f) - 0.5f) * 2f; float tilt = Mathf.Sign(tn) * Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(0.18f, 0.42f, Mathf.Abs(tn))) * tiltDegrees;
        // a shake: a short burst from side to side that dies out
        if (shakeT < 0f && t > nextShake) shakeT = 0f;
        float shake = 0f;
        if (shakeT >= 0f)
        {
            shakeT += dt; float e = Mathf.Clamp01(shakeT / 0.08f) * Mathf.Exp(-shakeT * 3.2f);
            shake = Mathf.Sin(shakeT * 2f * Mathf.PI * 5.5f) * shakeDegrees * e;
            if (shakeT > 1.1f) { shakeT = -1f; nextShake = t + shakeEvery * (0.6f + 0.9f * Mathf.PerlinNoise(t, seed + 59f)); }
        }
        int n = neck.Count + 1;
        for (int i = 0; i < n; i++)
        {
            Transform b = i < neck.Count ? neck[i] : head; float share = (i == n - 1 ? 0.55f : 0.45f / Mathf.Max(1, neck.Count));
            Turn(b, yaw * share * s, up); Turn(b, pit * share * s, side);
        }
        Vector3 nose = head.position - (neck.Count > 0 ? neck[neck.Count - 1].position : hips.position); nose -= up * Vector3.Dot(nose, up);
        Vector3 axis = nose.sqrMagnitude > 1e-6f ? nose.normalized : fwd;                                  // the way the head points, level: tilts and shakes turn about it
        Turn(head, (tilt + shake) * s, axis);
        if (neck.Count > 0) Turn(neck[neck.Count - 1], shake * 0.35f * s, axis);
    }
}
