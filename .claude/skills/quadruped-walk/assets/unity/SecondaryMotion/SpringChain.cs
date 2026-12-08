using UnityEngine;

/// Dynamic bones: a damped spring chain on top of the animated pose. Runs after QuadrupedIdle (9000) and QuadrupedRig (10000).
/// The bones do all the motion and lie down on the ground by themselves; the squish shader is switched on only near contact.
[DefaultExecutionOrder(11000)]
public class SpringChain : MonoBehaviour
{
    public SpringChainProfile profile;
    [Tooltip("Bone names from root to tip. Empty = the profile's.")] public string[] bonesOverride = new string[0];
    [Tooltip("How loose this part is: 0 = animation only, 1 = as the profile says, 2 = twice as loose.")] [Range(0f, 2f)] public float jiggle = 1f;
    [Tooltip("Set it on the part that touches the ground (tail). Empty = no shader work at all.")] public SkinnedMeshRenderer squishRenderer;
    [Tooltip("Layers to ray cast for the ground. Nothing = the plane y = groundY.")] public LayerMask groundMask = 0;
    public float groundY = 0f;

    [Tooltip("Master blend: 0 = the rig's animation, 1 = the simulation (times the profile's root and tip blend).")] [Range(0f, 1f)] public float blend = 1f;

    static readonly int PointsId = Shader.PropertyToID("_ChainPoints"), TopId = Shader.PropertyToID("_ChainTop"), PlaneId = Shader.PropertyToID("_GroundPlane"), SquishId = Shader.PropertyToID("_Squish");
    const float MaxStep = 1f / 90f, MaxOmega = 75f;
    [System.NonSerialized] Transform[] bones;                     // null again after a script reload in play mode: LateUpdate binds anew
    const int ShaderPoints = 6;                                       // joints + tip of a five-bone tail; GroundSquish.hlsl has the same number
    readonly Vector4[] points = new Vector4[ShaderPoints], top = new Vector4[ShaderPoints];
    float sink, sinkVel; bool[] down;
    Vector3[] pos, vel, anim, animOld; float[] len;
    Vector3 tipLocal; float tipLen, pressed; bool ready; Material mat; MaterialPropertyBlock block;

    public string[] BoneNames { get { return bonesOverride != null && bonesOverride.Length > 0 ? bonesOverride : profile ? profile.bones : new string[0]; } }
    /// 0 = the shader does nothing, 1 = touching.
    public float Contact { get; private set; }
    /// Distance between the simulated and the animated tip, metres.
    public float Pressed { get { return pressed; } }
    public Vector4[] ShaderTop { get { return top; } }
    public Vector4[] ShaderData { get { return points; } }
    public Transform[] Bones { get { return bones; } }
    public Vector3 Tip { get { return bones != null ? bones[bones.Length - 1].position + bones[bones.Length - 1].TransformDirection(tipLocal) * tipLen : transform.position; } }
    public float TipOffset { get { return ready ? Vector3.Distance(pos[pos.Length - 1], anim[anim.Length - 1]) : 0f; } }

    void OnEnable() { ready = false; }
    void OnDisable() { Restore(); Contact = 0f; pressed = 0f; Push(Vector4.zero, Vector4.zero); }
    void OnDestroy() { if (mat) Destroy(mat); }
    // Update runs before the Animator. It does not write every bone every frame (a held clip, constant curves), and then last frame's
    // simulated rotation would be read back as animation and bent again, until an ear lies folded. So the clean pose is put back first.
    void Update()
    {
        if (bones == null) { if (!Bind()) return; for (int i = 0; i < bones.Length; i++) clean[i] = rest[i]; }
        Restore();
    }
    void Restore() { if (bones != null) for (int i = 0; i < bones.Length; i++) bones[i].localRotation = clean[i]; }
    void LateUpdate() { if (bones == null) return; Solve(Time.deltaTime); }
    Quaternion[] clean, rest;

    public bool Bind()
    {
        var names = BoneNames; int n = names.Length; bones = null; ready = false;
        if (n == 0) return false;
        var found = new Transform[n]; var all = GetComponentsInChildren<Transform>(true);
        for (int i = 0; i < n; i++)
        {
            foreach (var t in all) if (t.name == names[i]) { found[i] = t; break; }
            if (!found[i]) { Debug.LogError("SpringChain: bone not found: " + names[i], this); enabled = false; return false; }
        }
        bones = found; pos = new Vector3[n + 1]; vel = new Vector3[n + 1]; anim = new Vector3[n + 1]; animOld = new Vector3[n + 1]; len = new float[n]; down = new bool[n + 1];
        clean = new Quaternion[n]; rest = new Quaternion[n];
        var smr = GetComponentInChildren<SkinnedMeshRenderer>(); var sb = smr.bones; var bind = smr.sharedMesh.bindposes;      // rest rotations from the bind pose, not from whatever pose the scene was saved in
        for (int i = 0; i < n; i++)
        {
            int c = System.Array.IndexOf(sb, bones[i]), q = System.Array.IndexOf(sb, bones[i].parent);
            rest[i] = c >= 0 && q >= 0 ? (bind[q] * bind[c].inverse).rotation : bones[i].localRotation; clean[i] = bones[i].localRotation;
        }
        // The last bone has no child. Its direction comes from the previous bone's local child direction (same axis in every bone of the rig).
        tipLen = n > 1 ? Vector3.Distance(bones[n - 1].position, bones[n - 2].position) : 0.1f;
        tipLocal = n > 1 ? bones[n - 2].InverseTransformDirection(bones[n - 1].position - bones[n - 2].position).normalized : Vector3.up;
        if (squishRenderer && Application.isPlaying && !mat) { mat = new Material(squishRenderer.sharedMaterial); squishRenderer.sharedMaterial = mat; }
        return true;
    }

    /// Call after a teleport.
    public void ResetChain() { ready = false; }

    void Push(Vector4 plane, Vector4 squish)
    {
        if (!squishRenderer) return;
        if (mat) { mat.SetVector(PlaneId, plane); mat.SetVector(SquishId, squish); return; }
        if (Application.isPlaying) return;
        if (block == null) block = new MaterialPropertyBlock();      // edit mode: nothing is written into the scene or the material
        block.SetVector(PlaneId, plane); block.SetVector(SquishId, squish); squishRenderer.SetPropertyBlock(block);
    }

    /// A wide rounding would leave the pressed skin hovering; this is how much, so the shader can take it off again.
    static float Settle(float depth, float k) { return 0.5f * (Mathf.Sqrt(depth * depth + k * k) - depth) * Mathf.Clamp01(depth / Mathf.Max(1e-3f, k)); }
    /// Height at which the bone line rests on the ground.
    float Core(int i, float u) { return i < profile.skinBelow.Length ? profile.skinBelow[i] * profile.firmness : Mathf.Lerp(profile.radiusRoot, profile.radiusTip, u) * profile.solidCore; }

    public void Solve(float dt)
    {
        if (bones == null || dt <= 0f) return;
        var p = profile; int n = bones.Length;
        for (int i = 0; i < n; i++) { anim[i] = bones[i].position; clean[i] = bones[i].localRotation; }
        anim[n] = anim[n - 1] + bones[n - 1].TransformDirection(tipLocal) * tipLen;
        for (int i = 0; i < n; i++) len[i] = Vector3.Distance(anim[i], anim[i + 1]);
        bool wake = !ready; if (wake) { for (int i = 0; i <= n; i++) { pos[i] = animOld[i] = anim[i]; vel[i] = Vector3.zero; down[i] = false; } ready = true; sink = sinkVel = 0f; }

        Vector3 up = Vector3.up; float d = -groundY;
        if (p.collideGround && groundMask.value != 0)
        {
            Vector3 from = pos[(n + 1) / 2]; RaycastHit hit;
            if (Physics.Raycast(from + Vector3.up * 0.5f, Vector3.down, out hit, 2f, groundMask, QueryTriggerInteraction.Ignore)) { up = hit.normal; d = -Vector3.Dot(up, hit.point); }
            else d = -(from.y - 10f);
        }

        dt = Mathf.Min(dt, 0.1f); int steps = Mathf.Max(1, Mathf.CeilToInt(dt / MaxStep)); float h = dt / steps, loose = Mathf.Max(jiggle, 0.02f);
        if (wake) { h = MaxStep; steps = 270; }                          // settle for three seconds before the first frame is shown: no jerk on start
        for (int s = 1; s <= steps; s++)
        {
            float a = (float)s / steps; pos[0] = Vector3.Lerp(animOld[0], anim[0], a);
            if (p.collideGround) { float ww = 2f * Mathf.PI * p.wobbleFrequency; sinkVel = (sinkVel - h * ww * ww * sink) / (1f + 2f * p.wobbleDamping * ww * h + ww * ww * h * h); sink = Mathf.Clamp(sink + sinkVel * h, -0.04f, 0.08f); }
            for (int i = 1; i <= n; i++)
            {
                float u = n > 1 ? (i - 1f) / (n - 1f) : 0f;
                // Each bone aims at its own animated direction, not its parent's bent one: a root lifted by the ground must not turn the tip up.
                Vector3 want = Vector3.Lerp(animOld[i] - animOld[i - 1], anim[i] - anim[i - 1], a), old = pos[i];
                float w = Mathf.Min(2f * Mathf.PI * Mathf.Lerp(p.frequencyRoot, p.frequencyTip, u) / loose, MaxOmega);
                // Implicit damped spring: stable at any frame rate.
                Vector3 v = (vel[i] + h * (w * w * (pos[i - 1] + want - old) - Vector3.up * p.gravity)) / (1f + 2f * p.dampingRatio * w * h + w * w * h * h);
                Vector3 x = old + v * h, dir = x - pos[i - 1]; if (dir.sqrMagnitude < 1e-10f) dir = want;
                dir = Vector3.RotateTowards(want.normalized, dir.normalized, p.maxBend * Mathf.Deg2Rad, 0f);
                x = pos[i - 1] + dir * len[i - 1]; bool touch = false; float brake = 0f; Vector3 hit0 = (x - old) / h;
                if (p.collideGround)
                {
                    // The ground wins over the bend limit. Lift the point, then swing it outwards so the bone keeps its length.
                    float core = Core(i, u) - sink;
                    float over = Vector3.Dot(up, x) + d - core;
                    if (over < p.landingSoftness) brake = 1f - Mathf.Max(0f, over) / p.landingSoftness;
                    if (over < 0f)
                    {
                        // The first bones rise to their height gradually, so the line leaves the pelvis without a step.
                        float hp = Vector3.Dot(up, pos[i - 1]) + d, rise = Mathf.Clamp(core - hp, -len[i - 1], len[i - 1] * p.maxRise);
                        Vector3 flat = Vector3.ProjectOnPlane(x - pos[i - 1], up);
                        if (flat.sqrMagnitude < 1e-8f) flat = Vector3.ProjectOnPlane(want, up);
                        if (flat.sqrMagnitude < 1e-8f) flat = Vector3.ProjectOnPlane(transform.right, up);
                        x = pos[i - 1] + up * rise + flat.normalized * Mathf.Sqrt(Mathf.Max(0f, len[i - 1] * len[i - 1] - rise * rise)); touch = true;
                    }
                }
                vel[i] = (x - old) / h;
                if (brake > 0f && !touch) vel[i] -= up * (Mathf.Min(0f, Vector3.Dot(vel[i], up)) * brake * (1f - Mathf.Exp(-25f * h)));      // slow down before the ground, do not change where it rests
                if (touch && !down[i] && !wake) sinkVel += Mathf.Min(0.6f, Mathf.Max(0f, -Vector3.Dot(hit0, up))) * p.wobble / n;      // landing: sink in, then spring back
                down[i] = touch;
                if (touch) vel[i] = Vector3.ProjectOnPlane(vel[i], up) * Mathf.Pow(Mathf.Max(1e-4f, p.slide), h);
                pos[i] = x;
            }
        }
        for (int i = 0; i <= n; i++) { animOld[i] = anim[i]; if (wake) vel[i] = Vector3.zero; }

        float master = blend * Mathf.Clamp01(jiggle * 10f), deep = float.NegativeInfinity, near = float.NegativeInfinity;
        for (int i = 0; i < n; i++)
        {
            Vector3 now = (i + 1 < n ? bones[i + 1].position : bones[i].position + bones[i].TransformDirection(tipLocal) * tipLen) - bones[i].position;
            // Blend the direction between the animated and the simulated one, then turn the bone to it: the parent's bend is not counted twice.
            float mix = master * Mathf.Lerp(p.blendRoot, p.blendTip, n > 1 ? i / (n - 1f) : 1f);
            Vector3 aim = Vector3.Slerp((anim[i + 1] - anim[i]).normalized, (pos[i + 1] - pos[i]).normalized, mix);
            bones[i].rotation = Quaternion.FromToRotation(now, aim) * bones[i].rotation;
            float r = Mathf.Lerp(p.radiusRoot, p.radiusTip, n > 1 ? i / (n - 1f) : 0f);
            // Where the blended bone really is, not where the simulation wanted it.
            Vector3 end = bones[i].position + bones[i].TransformDirection(i + 1 < n ? bones[i].InverseTransformDirection(bones[i + 1].position - bones[i].position) : tipLocal * tipLen);
            float height = Vector3.Dot(up, end) + d; deep = Mathf.Max(deep, Mathf.Min(r, r - height));
            near = Mathf.Max(near, (i + 1 < p.skinBelow.Length ? p.skinBelow[i + 1] : 0.3f) - height);
        }
        if (!squishRenderer || !p.collideGround) return;
        float was = Contact; Contact = Mathf.Clamp01(1f + near / Mathf.Max(1e-3f, p.contactMargin));
        pressed = wake ? Mathf.Max(0f, deep) : Mathf.Lerp(pressed, Mathf.Max(0f, deep), 1f - Mathf.Exp(-18f * dt));
        if (Contact > 0f && n + 1 == ShaderPoints)
        {
            // Volume: the ground cuts the height from (below + above) to (axis height + above); the width grows by the same factor.
            Vector3 q = bones[0].position;
            for (int i = 0; i <= n; i++)
            {
                if (i > 0) q = i < n ? bones[i].position : q + bones[n - 1].TransformDirection(tipLocal) * tipLen;
                float spread = 1f;
                if (i < p.skinBelow.Length && i < p.skinAbove.Length)
                {
                    float axis = Vector3.Dot(up, q) + d, full = p.skinBelow[i] + p.skinAbove[i], left = Mathf.Max(0.02f, Mathf.Min(axis + Mathf.Max(0f, p.skinBelow[i] - axis) * p.topRise, p.skinBelow[i]) + p.skinAbove[i]);
                    spread = Mathf.Clamp(1f + (full / left - 1f) * p.volume, 1f, p.maxSpread);
                }
                float press = i < p.skinBelow.Length ? Mathf.Max(0f, p.skinBelow[i] - (Vector3.Dot(up, q) + d)) : 0f;
                points[i] = new Vector4(q.x, q.y, q.z, spread); top[i] = new Vector4(press * p.topRise, Mathf.Max(0.05f, Vector3.Dot(up, q) + d + (i < p.skinAbove.Length ? p.skinAbove[i] : 0f)), Settle(press * 1.1f, p.contactSoftness), 0f);
            }
            Shader.SetGlobalVectorArray(TopId, top); Shader.SetGlobalVectorArray(PointsId, points);               // one squashed animal at a time; a second one would need its own buffer
        }
        if (Contact > 0f || was > 0f) Push(new Vector4(up.x, up.y, up.z, d), new Vector4(Contact, p.contactSoftness, p.bulge * pressed, Mathf.Max(1e-3f, p.bulgeHeight)));
    }
}
