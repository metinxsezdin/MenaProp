using System.Linq;
using UnityEditor;
using UnityEngine;

/// Fox FBX import: no cameras or lights. Vertex colour: red = tail weight (squish mask), green = ear weight (both ear bones),
/// blue = weight of the ear's tip bone, alpha = place along the tail, 0 at the first joint, 1 at the tip.
public class SoftMaskPostprocessor : AssetPostprocessor
{
    bool Mine { get { return assetPath.StartsWith("Assets/Fox/") || assetPath.StartsWith("Assets/FoxChase/"); } }
    public override uint GetVersion() { return 6; }
    void OnPreprocessModel()
    {
        if (!Mine) return;
        var m = (ModelImporter)assetImporter; m.importCameras = false; m.importLights = false; m.isReadable = true;
        m.animationType = ModelImporterAnimationType.Generic;
    }
    /// Joints and tip of the tail in the mesh's own bind space.
    public static Vector3[] TailLine(SkinnedMeshRenderer r)
    {
        var bp = r.sharedMesh.bindposes; var b = r.bones; var p = new Vector3[6];
        for (int i = 0; i < 5; i++) { int k = System.Array.FindIndex(b, t => t.name == "tail_" + "abcde"[i]); if (k < 0) return null; p[i] = bp[k].inverse.MultiplyPoint3x4(Vector3.zero); }
        p[5] = p[4] + (p[4] - p[3]); return p;
    }
    /// Nearest place on the line, 0..1.
    public static float Along(Vector3[] p, Vector3 v)
    {
        float best = float.MaxValue, at = 0f;
        for (int i = 0; i < p.Length - 1; i++)
        {
            Vector3 s = p[i + 1] - p[i]; float t = Mathf.Clamp01(Vector3.Dot(v - p[i], s) / s.sqrMagnitude), d = (v - p[i] - s * t).sqrMagnitude;
            if (d < best) { best = d; at = (i + t) / (p.Length - 1); }
        }
        return at;
    }
    void OnPostprocessModel(GameObject root)
    {
        if (!Mine) return;
        foreach (var r in root.GetComponentsInChildren<SkinnedMeshRenderer>(true))
        {
            if (r.name.StartsWith("Fur_")) continue;   // fur cards carry their own colour and tip thinness in the vertex colours
            var mesh = r.sharedMesh; var w = mesh.boneWeights; var v = mesh.vertices; var c = new Color32[mesh.vertexCount]; var names = r.bones.Select(b => b.name).ToArray(); var line = TailLine(r);
            for (int i = 0; i < c.Length && i < w.Length; i++)
            {
                float tail = 0f, ear = 0f, tip = 0f;
                for (int k = 0; k < 4; k++)
                {
                    int b = k == 0 ? w[i].boneIndex0 : k == 1 ? w[i].boneIndex1 : k == 2 ? w[i].boneIndex2 : w[i].boneIndex3; float x = k == 0 ? w[i].weight0 : k == 1 ? w[i].weight1 : k == 2 ? w[i].weight2 : w[i].weight3;
                    if (names[b].StartsWith("tail")) tail += x; if (names[b].StartsWith("ear")) { ear += x; if (names[b].EndsWith("_b")) tip += x; }
                }
                c[i] = new Color32(B(tail * 1.8f), B(ear), B(tip), line == null ? (byte)0 : B(Along(line, v[i])));
            }
            mesh.colors32 = c;
            var soft = new Vector4[v.Length]; Matrix4x4 toRoot = root.transform.worldToLocalMatrix * r.transform.localToWorldMatrix;
            for (int i = 0; i < v.Length; i++) { Vector3 p = toRoot.MultiplyPoint3x4(v[i]); soft[i] = new Vector4(Throat(p), Cheek(p, 1f), Cheek(p, -1f), Belly(p)); }
            mesh.SetUVs(1, soft);
        }
    }
    // Areas the user drew (8 Dec), in model space: nose towards -x, up y, sides +-z, metres. Same centres as Fox_Soft.asset.
    public static readonly Vector3 ThroatCentre = new Vector3(-0.72f, 0.76f, 0f), CheekCentre = new Vector3(-0.62f, 0.95f, 0.19f), BellyCentre = new Vector3(-0.01f, 0.6f, 0f);
    static float Ball(Vector3 d, Vector3 r) { d = new Vector3(d.x / r.x, d.y / r.y, d.z / r.z); return 1f - Mathf.SmoothStep(0f, 1f, d.magnitude); }
    static float Ramp(float a, float b, float x) { return Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(a, b, x)); }
    static float Throat(Vector3 p) { return Mathf.Clamp01(1.6f * Ball(p - ThroatCentre, new Vector3(0.17f, 0.22f, 0.2f))) * Ramp(0.93f, 0.85f, p.y); }          // not the jaw
    static float Cheek(Vector3 p, float s) { var c = CheekCentre; c.z *= s; return Mathf.Clamp01(1.6f * Ball(p - c, new Vector3(0.16f, 0.14f, 0.12f))) * Ramp(0.1f, 0.17f, p.z * s); }
    static float Belly(Vector3 p) { return Mathf.Clamp01(1.4f * Ball(p - BellyCentre, new Vector3(0.18f, 0.16f, 0.4f))) * Ramp(0.12f, 0.02f, p.x) * Ramp(0.44f, 0.52f, p.y); }          // not the thigh
    static byte B(float x) { return (byte)Mathf.RoundToInt(Mathf.Clamp01(x) * 255f); }
}
