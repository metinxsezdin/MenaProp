// Fur lookdev (2026-12-09): the animal's fur cards in its rest pose under the groom notes' check-list lights, one picture
// each, the same camera. Menu: MenaProp / Quadruped / Fur lookdev pictures.  Batch: -executeMethod QuadrupedFurLookdev.Run
// Needs an FBX with Fur_LOD0..2 (fur-card-groom lods.py) in the animal's folder (quadruped_animal.txt) or anywhere.
// Writes <project>/lookdev/<n>_<name>.png and lookdev.txt (shader values used, triangles per LOD).
//   1 front light     the coat should read as one soft volume, cards not picked out one by one
//   2 side light      a soft shadow edge (a broken one means the normals were recalculated: Normals = Import)
//   3 back light      the silhouette glows, the inside stays calm (the subsurface rim)
//   4 low back sun    the target video's warm low sun from behind
//   5 in shade        ambient only: the rim must not glow like a lamp
//   6-8 LOD0/1/2      at their distances: no jump in colour or silhouette
// The body gets the FurCards material too: its vertex colour is the fur's root colour (alpha 0, no rim), so the gaps
// between the cards read as fur, not skin.
using System.IO;
using System.Linq;
using System.Text;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;

public static class QuadrupedFurLookdev
{
    [MenuItem("MenaProp/Quadruped/Fur lookdev pictures")]
    public static void Run()
    {
        var log = new StringBuilder();
        string root = Directory.GetParent(Application.dataPath).FullName, outDir = Path.Combine(root, "lookdev", System.DateTime.Now.ToString("HHmmss"));
        Directory.CreateDirectory(outDir);
        string folder = null; var f = Path.Combine(root, "quadruped_animal.txt");
        if (File.Exists(f)) { folder = File.ReadAllText(f).Trim().Replace('\\', '/'); if (!AssetDatabase.IsValidFolder(folder)) folder = null; }
        var guids = folder != null ? AssetDatabase.FindAssets("t:Model", new[] { folder }) : AssetDatabase.FindAssets("t:Model");
        string path = guids.Select(AssetDatabase.GUIDToAssetPath).FirstOrDefault(p => Path.GetFileName(p).ToLower().Contains("walk"));
        if (path == null) { Finish(log.AppendLine("no walk FBX found"), outDir, 1); return; }
        EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        var fox = (GameObject)Object.Instantiate(AssetDatabase.LoadAssetAtPath<GameObject>(path)); fox.name = "Fox";
        foreach (var a in fox.GetComponentsInChildren<Animator>()) a.enabled = false;                  // rest pose
        var fur = fox.GetComponentsInChildren<SkinnedMeshRenderer>(true).Where(r => r.name.StartsWith("Fur_LOD")).OrderBy(r => r.name).ToArray();
        if (fur.Length == 0) { Finish(log.AppendLine("no Fur_LOD meshes in " + path), outDir, 1); return; }
        var sh = Shader.Find("Realm/FurCards"); var mat = new Material(sh); mat.SetColor("_SubsurfaceColor", QuadrupedDemoBuilder.FurSubsurface(fur[0]));
        bool fade = System.Environment.GetCommandLineArgs().Contains("-nofade") == false;          // -nofade: the hard tips, to compare
        if (fade) { mat.SetFloat("_TipFade", 1); mat.EnableKeyword("_TIPFADE"); } else { mat.SetFloat("_TipFade", 0); mat.DisableKeyword("_TIPFADE"); }
        var body = fox.GetComponentsInChildren<SkinnedMeshRenderer>(true).Where(r => !r.name.StartsWith("Fur_")).ToArray();
        foreach (var r in fur.Concat(body)) { r.sharedMaterials = r.sharedMaterials.Select(_ => mat).ToArray(); r.updateWhenOffscreen = true; }
        foreach (var r in fur) r.shadowCastingMode = ShadowCastingMode.Off;
        log.AppendLine("model " + path + " | pipeline " + (GraphicsSettings.currentRenderPipeline ? GraphicsSettings.currentRenderPipeline.name : "built-in") + " | colour space " + PlayerSettings.colorSpace);
        log.AppendLine("fur " + string.Join(", ", fur.Select(r => r.name + " " + r.sharedMesh.triangles.Length / 3 + " tris")));
        log.AppendLine("  tip fade " + (mat.IsKeywordEnabled("_TIPFADE") ? "on from " + mat.GetFloat("_FadeStart") : "off"));
        foreach (var p in new[] { "_Wrap", "_SubsurfaceStrength", "_RimBase", "_RimPower", "_BackPower", "_RootThin" }) log.AppendLine("  " + p + " " + mat.GetFloat(p));
        log.AppendLine("  _SubsurfaceColor " + mat.GetColor("_SubsurfaceColor"));

        var b = new Bounds(fox.transform.position, Vector3.zero); foreach (var r in body) b.Encapsulate(r.bounds);
        var ground = GameObject.CreatePrimitive(PrimitiveType.Plane); ground.transform.localScale = Vector3.one * 10; ground.transform.position = new Vector3(b.center.x, b.min.y, b.center.z);
        var gm = new Material(Shader.Find(GraphicsSettings.currentRenderPipeline ? "Universal Render Pipeline/Lit" : "Standard")) { color = new Color(.55f, .56f, .58f) }; ground.GetComponent<Renderer>().sharedMaterial = gm;
        var sun = new GameObject("Sun").AddComponent<Light>(); sun.type = LightType.Directional; sun.shadows = LightShadows.Soft;
        RenderSettings.ambientMode = AmbientMode.Trilight; RenderSettings.ambientSkyColor = new Color(.52f, .56f, .64f); RenderSettings.ambientEquatorColor = new Color(.42f, .42f, .44f); RenderSettings.ambientGroundColor = new Color(.25f, .24f, .23f);
        var cam = new GameObject("Cam").AddComponent<Camera>(); cam.backgroundColor = new Color(.80f, .81f, .84f); cam.clearFlags = CameraClearFlags.SolidColor; cam.fieldOfView = 30;
        float size = b.size.magnitude; Vector3 side = Vector3.Cross(Vector3.up, Facing(fox, body)).normalized, fwd = Facing(fox, body);
        void Place(float dist) { cam.transform.position = b.center + (fwd * .55f + side * -1f + Vector3.up * .35f).normalized * size * dist; cam.transform.LookAt(b.center); }
        int n = 0;
        void Shot(string name, Vector3 lightFrom, Color col, float inten, int lod = 0, float dist = 1.25f)
        {
            sun.transform.rotation = Quaternion.LookRotation(-lightFrom.normalized); sun.color = col; sun.intensity = inten; sun.enabled = inten > 0;
            for (int i = 0; i < fur.Length; i++) fur[i].enabled = i == lod;
            Place(dist); var rt = new RenderTexture(960, 540, 24); cam.targetTexture = rt; cam.Render(); RenderTexture.active = rt;
            var img = new Texture2D(960, 540, TextureFormat.RGB24, false); img.ReadPixels(new Rect(0, 0, 960, 540), 0, 0); img.Apply();
            File.WriteAllBytes(Path.Combine(outDir, (++n) + "_" + name + ".png"), img.EncodeToPNG()); cam.targetTexture = null; RenderTexture.active = null; Object.DestroyImmediate(rt);
            log.AppendLine("shot " + n + " " + name);
        }
        Vector3 toCam() => (cam.transform.position - b.center).normalized;
        Place(1.25f); Vector3 c = toCam();
        Shot("front_light", c + Vector3.up * .6f, Color.white, 1.1f);
        Shot("side_light", Vector3.Cross(Vector3.up, c) + Vector3.up * .4f, Color.white, 1.1f);
        Shot("back_light", -c + Vector3.up * .5f, Color.white, 1.3f);
        Shot("low_back_sun", -c + Vector3.up * .15f, new Color(1f, .78f, .55f), 1.6f);
        Shot("in_shade", Vector3.up, Color.white, 0f);
        for (int i = 0; i < fur.Length; i++) Shot("lod" + i, c + Vector3.up * .6f, Color.white, 1.1f, i, 1.25f + 2.5f * i);
        Finish(log, outDir, 0);
    }
    static Vector3 Facing(GameObject fox, SkinnedMeshRenderer[] body)
    {
        var t = fox.GetComponentsInChildren<Transform>(); var hips = t.FirstOrDefault(x => x.name == "hips"); var head = t.FirstOrDefault(x => x.name == "head");
        var d = hips && head ? head.position - hips.position : fox.transform.forward; d.y = 0; return d.normalized;
    }
    static void Finish(StringBuilder log, string outDir, int code)
    {
        File.WriteAllText(Path.Combine(outDir, "lookdev.txt"), log.ToString()); Debug.Log("LOOKDEV " + log);
        if (Application.isBatchMode) EditorApplication.Exit(code);
    }
}
