// test only (sandbox_primate): the furred P2 monkey playing climb_p2.fbx up trunks of three thicknesses, with
// MonkeyTrunkGrip fitting hands, feet and digits to each trunk; filmed to film_climb/*.jpg (+ close-ups film_climb/close_*).
// The clip climbs in place (paws slide back at 1.29 m/s), so each root is moved up its trunk at that speed.
// Batch: -executeMethod MonkeyClimbFilm.Film
using System.IO; using System.Linq; using System.Collections.Generic;
using UnityEngine; using UnityEditor; using UnityEditor.SceneManagement; using UnityEngine.Rendering;
public static class MonkeyClimbFilm
{
    const string FBX = "Assets/MonkeyP2/climb_p2.fbx"; const float SPEED = 1.29f, SECONDS = 6f, SPIRAL = 30f; const int FPS = 30;
    static readonly float[] RADII = { 0.12f, 0.3f, 0.55f }; static readonly float[] XS = { -6f, 0f, 6f };
    static void Log(string s) { Debug.Log("MONKEYCLIMB " + s); }
    [MenuItem("Monkey/Film Climb (fur)")]
    public static void Film()
    {
        var imp = (ModelImporter)AssetImporter.GetAtPath(FBX);
        imp.animationType = ModelImporterAnimationType.Generic; imp.materialImportMode = ModelImporterMaterialImportMode.None; imp.importCameras = false; imp.importLights = false;
        var cl = imp.defaultClipAnimations; foreach (var c in cl) c.loopTime = true; imp.clipAnimations = cl; imp.SaveAndReimport();
        var clip = AssetDatabase.LoadAllAssetsAtPath(FBX).OfType<AnimationClip>().First(c => !c.name.StartsWith("__preview"));
        Log("clip " + clip.name + " " + clip.length.ToString("0.000") + " s");
        var lit = Shader.Find("Universal Render Pipeline/Lit");
        var scene = EditorSceneManager.NewScene(NewSceneSetup.DefaultGameObjects, NewSceneMode.Single);
        var ground = GameObject.CreatePrimitive(PrimitiveType.Plane); ground.transform.localScale = Vector3.one * 4f;
        ground.GetComponent<Renderer>().sharedMaterial = new Material(lit) { color = new Color(0.36f, 0.40f, 0.30f) };
        var bark = new Material(lit) { color = new Color(0.36f, 0.28f, 0.21f) }; bark.SetFloat("_Smoothness", 0.1f);
        var mks = new List<GameObject>(); var grips = new List<MonkeyTrunkGrip>();
        for (int k = 0; k < RADII.Length; k++)
        {
            float r = RADII[k];
            var trunk = GameObject.CreatePrimitive(PrimitiveType.Cylinder); trunk.name = "Trunk_r" + r;
            trunk.transform.position = new Vector3(XS[k], 6f, 0f); trunk.transform.localScale = new Vector3(r * 2, 6f, r * 2);
            trunk.GetComponent<Renderer>().sharedMaterial = bark; Object.DestroyImmediate(trunk.GetComponent<Collider>());
            var mk = (GameObject)PrefabUtility.InstantiatePrefab(AssetDatabase.LoadAssetAtPath<GameObject>(FBX)); mk.name = "MonkeyClimb_r" + r;
            // clip forward (Blender +X = Unity local -X) -> world up; clip up (+Y) -> away from the trunk (-Z)
            mk.transform.rotation = Quaternion.LookRotation(Vector3.up, -Vector3.forward) * Quaternion.Inverse(Quaternion.LookRotation(Vector3.left, Vector3.up));
            mk.transform.position = new Vector3(XS[k], 0.25f, -r);
            var g = mk.AddComponent<MonkeyTrunkGrip>(); g.axisPoint = new Vector3(XS[k], 0, 0); g.axisDir = Vector3.up; g.radius = r; g.authoredRadius = 0.3f; g.applyInLateUpdate = false; g.Init();
            var fa = mk.AddComponent<P2FurAttach>(); fa.enabled = false;
            fa.furModel = AssetDatabase.LoadAssetAtPath<GameObject>("Assets/MonkeyP2Fur/MonkeyP2_Fur.fbx");
            fa.body = AssetDatabase.LoadAssetAtPath<Material>("Assets/MonkeyP2Fur/MonkeyP2_Body.mat");
            fa.cards = AssetDatabase.LoadAssetAtPath<Material>("Assets/MonkeyP2Fur/MonkeyP2_FurCards_Strands.mat");
            fa.fins = AssetDatabase.LoadAssetAtPath<Material>("Assets/MonkeyP2Fur/MonkeyP2_FurFins.mat"); fa.enabled = true;
            foreach (var smr in mk.GetComponentsInChildren<SkinnedMeshRenderer>(true)) { smr.forceMatrixRecalculationPerRender = true; smr.updateWhenOffscreen = true; }
            mks.Add(mk); grips.Add(g);
        }
        var sun = Object.FindObjectsByType<Light>(FindObjectsSortMode.None).First(); sun.transform.rotation = Quaternion.Euler(35f, -30f, 0f); sun.intensity = 1.3f; sun.shadows = LightShadows.Soft;
        RenderSettings.ambientMode = AmbientMode.Trilight; RenderSettings.ambientSkyColor = new Color(.55f, .58f, .65f); RenderSettings.ambientEquatorColor = new Color(.42f, .42f, .44f); RenderSettings.ambientGroundColor = new Color(.25f, .24f, .23f);
        string root = Directory.GetParent(Application.dataPath).FullName, film = Path.Combine(root, "film_climb");
        if (Directory.Exists(film)) Directory.Delete(film, true); Directory.CreateDirectory(film);
        ShaderUtil.allowAsyncCompilation = false;
        var cam = Camera.main; cam.backgroundColor = new Color(.78f, .82f, .86f); cam.clearFlags = CameraClearFlags.SolidColor;
        var rt = new RenderTexture(1600, 900, 24) { antiAliasing = 8 }; var img = new Texture2D(1600, 900, TextureFormat.RGB24, false);
        System.Action<string> shot = n => { cam.targetTexture = rt; cam.Render(); RenderTexture.active = rt; img.ReadPixels(new Rect(0, 0, 1600, 900), 0, 0); img.Apply(); File.WriteAllBytes(Path.Combine(film, n + ".jpg"), img.EncodeToJPG(92)); RenderTexture.active = null; cam.targetTexture = null; };
        // spiral path: the monkey's line slants BETA off the trunk axis, so it goes round as it climbs
        // (angular speed capped so a thin trunk does not spin it round).
        var phiOf = new System.Func<int, float, float>((k, t) => { float om = Mathf.Min(2.5f, SPEED * Mathf.Sin(SPIRAL * Mathf.Deg2Rad) / RADII[k]); return om * t; });
        var place = new System.Action<int, float>((k, t) =>
        {
            float r = RADII[k], om = Mathf.Min(2.5f, SPEED * Mathf.Sin(SPIRAL * Mathf.Deg2Rad) / r), beta = Mathf.Asin(Mathf.Clamp(om * r / SPEED, -1f, 1f));
            float phi = om * t, y = 0.25f + SPEED * Mathf.Cos(beta) * t;
            Vector3 n0 = -Vector3.forward, e0 = Vector3.Cross(Vector3.up, n0);
            Vector3 nn = Mathf.Cos(phi) * n0 + Mathf.Sin(phi) * e0, ee = Vector3.Cross(Vector3.up, nn);
            Vector3 Fw = Mathf.Cos(beta) * Vector3.up + Mathf.Sin(beta) * ee;
            mks[k].transform.SetPositionAndRotation(new Vector3(XS[k], y, 0f) + nn * r, Quaternion.LookRotation(Fw, nn) * Quaternion.Inverse(Quaternion.LookRotation(Vector3.left, Vector3.up)));
        });
        System.Action<float> pose = t =>
        {
            for (int k = 0; k < mks.Count; k++)
            {
                place(k, t); clip.SampleAnimation(mks[k], t % clip.length); place(k, t);
                grips[k].Apply(); if (Mathf.Abs(t % 0.25f) < 0.017f) Log("t " + t.ToString("0.00") + " r " + RADII[k] + " " + grips[k].debugText);
            }
        };
        int n = (int)(SECONDS * FPS);
        for (int i = -2; i < n; i++)
        {
            float t = Mathf.Max(0, i) / (float)FPS, y = 0.25f + SPEED * t; pose(t);
            cam.fieldOfView = 38f; var c0 = new Vector3(0.15f, y + 0.6f, 0f);
            float a = Mathf.Lerp(-115f, -80f, t / SECONDS) * Mathf.Deg2Rad;
            cam.transform.position = c0 + new Vector3(Mathf.Cos(a) * 7.2f, 0.8f, Mathf.Sin(a) * 7.2f); cam.transform.LookAt(c0);
            shot(i < 0 ? "warmup" : i.ToString("0000"));
        }
        // medium shot following the middle monkey (r 0.3), behind-quarter, to read the body's weight shift
        cam.fieldOfView = 34f;
        for (int i = 0; i < 4 * FPS; i++)
        {
            float t = i / (float)FPS, y = 0.25f + SPEED * t; pose(t);
            var mt = mks[1].transform; var c0 = mt.position + mt.up * 0.2f + Vector3.up * 0.6f;
            Vector3 nh = Vector3.ProjectOnPlane(mt.up, Vector3.up).normalized; Vector3 side = Vector3.Cross(Vector3.up, nh);
            cam.transform.position = c0 + nh * 3.4f - side * 1.6f + Vector3.up * 0.7f; cam.transform.LookAt(c0);
            shot("mid_" + i.ToString("0000"));
        }
        // close-ups of a gripping hand on each trunk (a frame where the left hand holds)
        cam.fieldOfView = 26f;
        foreach (var furOn in new[] { true, false })
        {
        foreach (var mk in mks) { var fa = mk.GetComponent<P2FurAttach>(); fa.enabled = false; fa.showFur = furOn; fa.enabled = true; foreach (var smr in mk.GetComponentsInChildren<SkinnedMeshRenderer>(true)) smr.forceMatrixRecalculationPerRender = true; }
        for (int k = 0; k < mks.Count; k++)
            foreach (float t in new[] { 2.10f, 2.62f })
            {
                pose(t); var hand = mks[k].GetComponentsInChildren<Transform>().First(x => x.name == ((t % 1.067f) < 0.3f ? "arm_left_c" : "arm_right_c"));
                var foot = mks[k].GetComponentsInChildren<Transform>().First(x => x.name == ((t % 1.067f) < 0.3f ? "leg_right_c" : "leg_left_c"));
                foreach (var (tr, nm) in new[] { (hand, "hand"), (foot, "foot") })
                {
                    var p = tr.position; var side = Vector3.ProjectOnPlane(p - new Vector3(XS[k], p.y, 0), Vector3.up).normalized;
                    cam.transform.position = p + side * 0.6f + Vector3.up * 0.12f + Vector3.back * 0.3f; cam.transform.LookAt(p);
                    shot("close_" + (furOn ? "fur" : "skin") + "_r" + RADII[k].ToString("0.00") + "_" + nm + "_" + t.ToString("0.00"));
                }
            }
        }
        EditorSceneManager.SaveScene(scene, "Assets/MonkeyP2/MonkeyClimbFilm.unity"); Log("done " + film + " frames " + n);
    }
}
