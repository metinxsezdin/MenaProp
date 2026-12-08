using UnityEngine;

/// Boneless jiggle. The springs feel only acceleration, so a steady walk does not drag the fur behind.
[DefaultExecutionOrder(11500)]
public class SoftSpots : MonoBehaviour
{
    public SoftSpotProfile profile; public SkinnedMeshRenderer body;
    [Range(0f, 2f)] public float strength = 1f;
    const int Max = 4; const float MaxStep = 1f / 90f;
    static readonly int OffsetId = Shader.PropertyToID("_SoftOffset");
    readonly Vector4[] shown = new Vector4[Max]; readonly Vector3[] off = new Vector3[Max], vel = new Vector3[Max], at = new Vector3[Max], speed = new Vector3[Max], local = new Vector3[Max];
    [System.NonSerialized] Transform[] bones; int warm;

    public Vector3 Offset(int i) { return shown[i]; }
    void OnEnable() { warm = 0; }
    void OnDisable() { for (int i = 0; i < Max; i++) shown[i] = Vector4.zero; Shader.SetGlobalVectorArray(OffsetId, shown); }
    void LateUpdate() { if (bones == null && !Bind()) return; Step(Time.deltaTime); }
    public void ResetSpots() { warm = 0; }

    public bool Bind()
    {
        bones = null; if (!profile || !body) return false;
        var b = body.bones; var bind = body.sharedMesh.bindposes; var found = new Transform[Mathf.Min(Max, profile.spots.Length)];
        Matrix4x4 toMesh = body.transform.worldToLocalMatrix * transform.localToWorldMatrix;
        for (int i = 0; i < found.Length; i++)
        {
            int k = System.Array.FindIndex(b, t => t.name == profile.spots[i].bone);
            if (k < 0) { Debug.LogError("SoftSpots: bone not found: " + profile.spots[i].bone, this); enabled = false; return false; }
            found[i] = b[k]; local[i] = bind[k].MultiplyPoint3x4(toMesh.MultiplyPoint3x4(profile.spots[i].centre));
        }
        bones = found; warm = 0; return true;
    }

    public void Step(float dt)
    {
        if (bones == null || dt <= 0f) return;
        dt = Mathf.Min(dt, 0.1f); int steps = Mathf.Max(1, Mathf.CeilToInt(dt / MaxStep)); float h = dt / steps;
        for (int i = 0; i < bones.Length; i++)
        {
            var s = profile.spots[i]; Vector3 p = bones[i].TransformPoint(local[i]), v = (p - at[i]) / dt;
            if (warm == 0) { off[i] = vel[i] = v = Vector3.zero; } else if (warm == 1) speed[i] = v;         // two frames to know a speed
            vel[i] -= v - speed[i]; speed[i] = v; at[i] = p; float w = 2f * Mathf.PI * s.frequency;
            for (int k = 0; k < steps; k++) { vel[i] = (vel[i] - h * w * w * off[i]) / (1f + 2f * s.damping * w * h + w * w * h * h); off[i] += vel[i] * h; }
            float m = off[i].magnitude * strength, lim = s.maxOffset;                                         // soft limit, no hard stop
            shown[i] = m > 1e-6f ? off[i] * (strength * lim * (float)System.Math.Tanh(m / lim) / m) : Vector3.zero;
        }
        warm = Mathf.Min(warm + 1, 2); Shader.SetGlobalVectorArray(OffsetId, shown);
    }
}
