using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

/// Puts the dynamic tail, ears and soft spots (throat, cheeks, belly) on the fox of the open scene. The scene builder calls it.
/// The settings live in Assets/QuadrupedDemo/Soft: they are made once with the approved values and then left alone, so they can be
/// tuned; only the tail's thickness is measured from the mesh again every time.
public static class SoftMotionSetup
{
    const string Dir = "Assets/QuadrupedDemo/Soft";
    static T Asset<T>(string name, System.Action<T> set) where T : ScriptableObject
    {
        string path = Dir + "/" + name + ".asset"; var a = AssetDatabase.LoadAssetAtPath<T>(path); if (a) return a;
        a = ScriptableObject.CreateInstance<T>(); set(a); AssetDatabase.CreateAsset(a, path); return a;
    }
    static SoftSpotProfile.Spot Spot(string n, string bone, Vector3 c, float f, float max) { return new SoftSpotProfile.Spot { name = n, bone = bone, centre = c, frequency = f, damping = 0.22f, maxOffset = max }; }

    [MenuItem("MenaProp/Quadruped/Add soft motion to the fox in the scene")]
    static void AddMenu() { var fox = GameObject.Find("Fox"); if (fox && Add(fox, 0)) EditorSceneManager.MarkSceneDirty(fox.scene); }

    /// False (and nothing changed) if the rig has no ear bones or the shader is missing.
    public static bool Add(GameObject fox, LayerMask ground)
    {
        var smr = fox.GetComponentsInChildren<SkinnedMeshRenderer>().FirstOrDefault(r => !r.name.StartsWith("Fur_")); var shader = Shader.Find("SecondaryMotion/SquishLit");   // the body, not a fur LOD
        if (!smr || !shader || fox.GetComponent<SpringChain>() || !smr.bones.Any(b => b.name == "ear_left_a") || SoftMaskPostprocessor.TailLine(smr) == null) return false;
        if (smr.sharedMesh.colors32.Length == 0) { Debug.LogWarning("SoftMotionSetup: the mesh has no masks. The fox FBX must be in Assets/Fox or Assets/FoxChase."); return false; }
        if (!AssetDatabase.IsValidFolder("Assets/QuadrupedDemo")) AssetDatabase.CreateFolder("Assets", "QuadrupedDemo");
        if (!AssetDatabase.IsValidFolder(Dir)) AssetDatabase.CreateFolder("Assets/QuadrupedDemo", "Soft");
        var mat = AssetDatabase.LoadAssetAtPath<Material>(Dir + "/Fox.mat"); if (!mat) { mat = new Material(shader); AssetDatabase.CreateAsset(mat, Dir + "/Fox.mat"); }
        smr.sharedMaterials = smr.sharedMaterials.Select(_ => mat).ToArray(); smr.updateWhenOffscreen = true;

        var tailP = Asset<SpringChainProfile>("Fox_Tail", p => { p.frequencyRoot = 5f; p.frequencyTip = 3.2f; p.dampingRatio = 0.45f; p.gravity = 1f; p.maxBend = 25f; p.firmness = 0.44f; p.topRise = 0.15f; p.volume = 0.22f; });
        var earP = Asset<SpringChainProfile>("Fox_Ear", p => { p.bones = new[] { "ear_left_a", "ear_left_b" }; p.blendRoot = 0.35f; p.blendTip = 0.8f; p.frequencyRoot = 6.5f; p.frequencyTip = 4.5f; p.dampingRatio = 0.25f; p.gravity = 0f; p.maxBend = 20f; p.collideGround = false; });
        var softP = Asset<SoftSpotProfile>("Fox_Soft", p =>
        {
            Vector3 c = SoftMaskPostprocessor.CheekCentre, o = new Vector3(c.x, c.y, -c.z);
            p.spots = new[] { Spot("throat", "neck_c", SoftMaskPostprocessor.ThroatCentre, 2.8f, 0.035f), Spot("cheek +z", "head", c, 3.8f, 0.025f), Spot("cheek -z", "head", o, 3.8f, 0.025f), Spot("belly", "spine_b", SoftMaskPostprocessor.BellyCentre, 3f, 0.018f) };
        });
        MeasureSkin(smr, tailP);

        var tail = fox.AddComponent<SpringChain>(); tail.profile = tailP; tail.squishRenderer = smr; tail.blend = 0.63f; tail.groundMask = ground;
        foreach (var s in new[] { "left", "right" }) { var e = fox.AddComponent<SpringChain>(); e.profile = earP; e.bonesOverride = new[] { "ear_" + s + "_a", "ear_" + s + "_b" }; e.blend = 0.23f; }
        var soft = fox.AddComponent<SoftSpots>(); soft.profile = softP; soft.body = smr; soft.strength = 0.49f;
        fox.AddComponent<SoftMotionToggle>(); return true;
    }

    // Skin below and above the bone line at each joint, in the bind pose, across the tail in its own vertical plane.
    static void MeasureSkin(SkinnedMeshRenderer smr, SpringChainProfile p)
    {
        var line = SoftMaskPostprocessor.TailLine(smr); var v = smr.sharedMesh.vertices; var c = smr.sharedMesh.colors32; var m = smr.transform.localToWorldMatrix; var L = line.Select(x => m.MultiplyPoint3x4(x)).ToArray();
        p.skinBelow = new float[6]; p.skinAbove = new float[6];
        for (int j = 0; j < 6; j++)
        {
            Vector3 t = (L[Mathf.Min(j + 1, 5)] - L[Mathf.Max(j - 1, 0)]).normalized, side = Vector3.Cross(Vector3.up, t).normalized, n = Vector3.Cross(t, side);
            for (int i = 0; i < v.Length; i++)
            {
                if (c[i].r < 128) continue; Vector3 d = m.MultiplyPoint3x4(v[i]) - L[j]; if (Mathf.Abs(Vector3.Dot(d, t)) > 0.035f) continue;
                float h = Vector3.Dot(d, n); p.skinBelow[j] = Mathf.Max(p.skinBelow[j], -h); p.skinAbove[j] = Mathf.Max(p.skinAbove[j], h);
            }
        }
        EditorUtility.SetDirty(p); AssetDatabase.SaveAssets();
        Debug.Log("DEMO soft motion: tail skin below the bones " + string.Join(" ", p.skinBelow.Select(x => x.ToString("F3"))) + " | above " + string.Join(" ", p.skinAbove.Select(x => x.ToString("F3"))));
    }
}
