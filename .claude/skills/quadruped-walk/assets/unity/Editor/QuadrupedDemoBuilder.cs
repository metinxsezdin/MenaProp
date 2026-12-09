// Builds a scene that shows QuadrupedRig at work: trot -> gaze slides to a mouse -> running pounce -> trot again.
// Menu: MenaProp / Quadruped / Build demo scene.  Batch: -executeMethod QuadrupedDemoBuilder.BuildAndTest
// Needs two FBX under Assets/: one whose name contains "trot" (a 30-frame cycle made in place, the take may hold several
// cycles) and one whose name contains "pounce_run" (the running take-off made for that trot). Edit TAKEOVER for other clips.
//
// Second scene, MenaProp / Quadruped / Build chase scene: the player moves a ball, the animal walks after it and pounces
// on it when it has caught up. Needs an FBX named *walk* (a 40-frame cycle in place) and one named *pounce_stand* (the
// standing pounce; it is entered at frame STAND_FROM, the end of its listening).
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using UnityEditor;
using UnityEditor.Animations;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;

public static class QuadrupedDemoBuilder
{
    const int CYCLE = 30;              // frames in one trot cycle
    const int TAKEOVER = 25;           // trot frame (from 0) after which the take-off clip takes over
    const int LOPE_CYCLE = 45, LOPE_FROM = 45;         // the lope: 72 fps, 3 cycles of 15 keys; the middle one, which starts as a hind paw lands
    const int GALLOP_CYCLE = 39, GALLOP_FROM = 45;   // frames in one gallop cycle (that clip is 72 fps, 3 cycles), and where to cut in: the left paws then swing about when the trot's do
    const int WALK_CYCLE = 40;         // frames in one walk cycle
    const int STAND_FROM = 61;         // frame of the standing pounce to come in at (from 0)
    const float TROT_RATE = 1.35f;     // the trot is played this much faster in the chase (a game choice: at its matched rate it is only a sixth faster than the walk)
    const string DIR = "Assets/QuadrupedDemo";
    static readonly StringBuilder log = new StringBuilder();
    static void Say(string s) { log.AppendLine(s); Debug.Log("DEMO " + s); }

    // quadruped_animal.txt next to Assets (one line, e.g. Assets/fox1; MenaProp writes it) picks the animal when the project
    // holds several: without it the first FBX anywhere whose name has the word is taken.
    static string Animal()
    {
        string f = Path.Combine(Directory.GetParent(Application.dataPath).FullName, "quadruped_animal.txt");
        string d = File.Exists(f) ? File.ReadAllText(f).Trim().Replace('\\', '/') : null;
        return !string.IsNullOrEmpty(d) && AssetDatabase.IsValidFolder(d) ? d : null;
    }
    // quadruped_scale.txt next to Assets (one number, e.g. 1.7) makes the animal that many times bigger in the chase scene.
    // Every distance, speed and threshold of the rig and the driver is in hip heights, so they grow with it; only the
    // ball's arrow-key speed is in metres and is scaled here.
    static float Size()
    {
        string f = Path.Combine(Directory.GetParent(Application.dataPath).FullName, "quadruped_scale.txt");
        float s; return File.Exists(f) && float.TryParse(File.ReadAllText(f).Trim(), System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out s) && s > 0.05f ? s : 1f;
    }
    static string Model(string word)
    {
        string d = Animal();
        var guids = d != null ? AssetDatabase.FindAssets("t:Model", new[] { d }) : AssetDatabase.FindAssets("t:Model");
        return guids.Select(AssetDatabase.GUIDToAssetPath).FirstOrDefault(p => Path.GetFileName(p).ToLower().Contains(word));
    }
    static AnimationClip Setup(string path, string clipName, bool loop, int frames, int from = 0)
    {
        var imp = (ModelImporter)AssetImporter.GetAtPath(path); imp.animationType = ModelImporterAnimationType.Generic;
        var c = imp.defaultClipAnimations[0]; c.name = clipName; c.loopTime = loop; c.firstFrame += from;
        if (frames > 0) c.lastFrame = c.firstFrame + frames;           // one cycle, first pose again at the end: an exact loop
        imp.clipAnimations = new[] { c }; imp.SaveAndReimport();
        return AssetDatabase.LoadAllAssetsAtPath(path).OfType<AnimationClip>().First(a => a.name == clipName);
    }
    static Material Mat(string name, Color col, Texture2D tex = null)
    {
        var sh = Shader.Find(GraphicsSettings.currentRenderPipeline != null ? "Universal Render Pipeline/Lit" : "Standard");
        var m = new Material(sh) { color = col }; if (tex) m.mainTexture = tex;
        AssetDatabase.CreateAsset(m, DIR + "/" + name + ".mat"); return m;
    }

    // Fur cards (fur-card-groom, MenaProp's fur step): meshes Fur_LOD0..2 skinned to the same bones. They get the FurCards
    // shader (vertex colour = fur colour, alpha = tip thinness; normals as imported, never recalculated) and an LOD Group
    // in which the body is in every level and the coat thins out with distance.
    static void FurSetup(GameObject fox)
    {
        var fur = fox.GetComponentsInChildren<SkinnedMeshRenderer>(true).Where(r => r.name.StartsWith("Fur_LOD")).OrderBy(r => r.name).ToArray();
        if (fur.Length == 0) return;
        var sh = Shader.Find("Realm/FurCards"); if (!sh) { Say("fur: the FurCards shader is missing, the coat keeps its imported material"); return; }
        string mp = DIR + "/FurCards.mat"; var m = AssetDatabase.LoadAssetAtPath<Material>(mp);
        if (!m) { m = new Material(sh); AssetDatabase.CreateAsset(m, mp); }
        m.SetColor("_SubsurfaceColor", FurSubsurface(fur[0])); m.SetFloat("_TipFade", 1); m.EnableKeyword("_TIPFADE"); EditorUtility.SetDirty(m);   // tips thin out (dithered)
        foreach (var r in fur) { r.sharedMaterials = r.sharedMaterials.Select(_ => m).ToArray(); r.updateWhenOffscreen = true; r.shadowCastingMode = ShadowCastingMode.Off; }   // the body casts the shadow; cards shadowing each other look speckled
        var body = fox.GetComponentsInChildren<Renderer>(true).Where(r => !r.name.StartsWith("Fur_")).ToArray();
        // the body's colour is its vertex colour too (Tripo's paint, or the colour the fur takes): the imported material
        // shows none of it, so the body gets the same shader without the tip fade
        string bp = DIR + "/FurBody.mat"; var bm = AssetDatabase.LoadAssetAtPath<Material>(bp);
        if (!bm) { bm = new Material(sh); AssetDatabase.CreateAsset(bm, bp); }
        bm.SetColor("_SubsurfaceColor", m.GetColor("_SubsurfaceColor")); bm.SetFloat("_TipFade", 0); bm.DisableKeyword("_TIPFADE"); EditorUtility.SetDirty(bm);
        foreach (var r in body.OfType<SkinnedMeshRenderer>().Where(r => r.sharedMesh && r.sharedMesh.colors32.Length > 0)) r.sharedMaterials = r.sharedMaterials.Select(_ => bm).ToArray();
        var lg =fox.GetComponent<LODGroup>(); if (!lg) lg = fox.AddComponent<LODGroup>(); float[] h = { .35f, .12f, .01f };
        lg.SetLODs(fur.Select((r, i) => new LOD(i < h.Length ? h[i] : .01f, body.Concat(new Renderer[] { r }).ToArray())).ToArray()); lg.RecalculateBounds();
        Say("fur: " + string.Join(", ", fur.Select(r => r.name + " " + (r.sharedMesh.triangles.Length / 3) + " tris")) + " (LOD Group, shader " + sh.name + ")");
    }

    // The light that comes through the fur's thin tips: the tips' own colour, lighter and a little more saturated (the groom
    // notes: never white; a blue coat glows light blue, a red fox warm orange).
    public static Color FurSubsurface(SkinnedMeshRenderer r)
    {
        var c = r.sharedMesh.colors32; if (c == null || c.Length == 0) return new Color(.9f, .8f, .7f);
        float R = 0, G = 0, B = 0; int n = 0;
        for (int i = 0; i < c.Length; i++) if (c[i].a > 150) { R += c[i].r; G += c[i].g; B += c[i].b; n++; }
        if (n == 0) return new Color(.9f, .8f, .7f);
        var avg = new Color(R / n / 255f, G / n / 255f, B / n / 255f); Color.RGBToHSV(avg, out float h, out float s, out float v);
        return Color.HSVToRGB(h, Mathf.Clamp01(s * 1.1f), 1f) * .55f + Color.white * .45f * Mathf.Lerp(1f, .6f, s);
    }

    [MenuItem("MenaProp/Quadruped/Build demo scene")]
    public static void Build()
    {
        string trotPath = Model("trot"), pouncePath = Model("pounce_run");
        if (trotPath == null || pouncePath == null) { Say("need an FBX named *trot* and one named *pounce_run* under Assets"); return; }
        if (!AssetDatabase.IsValidFolder(DIR)) AssetDatabase.CreateFolder("Assets", "QuadrupedDemo");
        var trot = Setup(trotPath, "Trot", true, CYCLE); var pounce = Setup(pouncePath, "Pounce", false, 0);
        Say("clips: Trot " + trot.length.ToString("0.00") + " s (loop), Pounce " + pounce.length.ToString("0.00") + " s");

        var ctrl = AnimatorController.CreateAnimatorControllerAtPath(DIR + "/Fox.controller");
        ctrl.AddParameter("Pounce", AnimatorControllerParameterType.Trigger);
        var sm = ctrl.layers[0].stateMachine;
        var sTrot = sm.AddState("Trot"); sTrot.motion = trot; var sPounce = sm.AddState("Pounce"); sPounce.motion = pounce; sm.defaultState = sTrot;
        var go = sTrot.AddTransition(sPounce); go.hasExitTime = true; go.exitTime = TAKEOVER / (float)CYCLE; go.hasFixedDuration = true; go.duration = 0.1f;
        go.AddCondition(AnimatorConditionMode.If, 0, "Pounce");
        var back = sPounce.AddTransition(sTrot); back.hasExitTime = true; back.exitTime = 0.97f; back.hasFixedDuration = true; back.duration = 0.35f;

        var scene = EditorSceneManager.NewScene(NewSceneSetup.DefaultGameObjects, NewSceneMode.Single);
        var tex = new Texture2D(64, 64, TextureFormat.RGB24, true);
        for (int y = 0; y < 64; y++) for (int x = 0; x < 64; x++)
            tex.SetPixel(x, y, (x < 2 || y < 2) ? new Color(0.20f, 0.20f, 0.22f) : (((x / 32) + (y / 32)) % 2 == 0 ? new Color(0.42f, 0.44f, 0.42f) : new Color(0.37f, 0.39f, 0.37f)));
        tex.Apply(); tex.wrapMode = TextureWrapMode.Repeat; AssetDatabase.CreateAsset(tex, DIR + "/Ground.asset");
        var ground = GameObject.CreatePrimitive(PrimitiveType.Plane); ground.name = "Ground"; ground.transform.localScale = new Vector3(60, 1, 60);
        var gm = Mat("Ground", Color.white, tex); gm.mainTextureScale = new Vector2(300, 300); ground.GetComponent<Renderer>().sharedMaterial = gm;   // 2 m squares

        var fox = (GameObject)PrefabUtility.InstantiatePrefab(AssetDatabase.LoadAssetAtPath<GameObject>(trotPath)); fox.name = "Fox"; FurSetup(fox);
        var anim = fox.GetComponent<Animator>(); if (!anim) anim = fox.AddComponent<Animator>();
        anim.runtimeAnimatorController = ctrl; anim.applyRootMotion = false; anim.cullingMode = AnimatorCullingMode.AlwaysAnimate;
        var rig = fox.AddComponent<QuadrupedRig>(); rig.rootFromPaws = true; rig.footLock = true; rig.lookSpeed = 70f; rig.lookMaxAngle = 80f; rig.Bind();
        var mouse = GameObject.CreatePrimitive(PrimitiveType.Sphere); mouse.name = "Mouse"; mouse.transform.localScale = Vector3.one * 0.12f * rig.HipHeight / 0.8f;
        Object.DestroyImmediate(mouse.GetComponent<Collider>()); mouse.GetComponent<Renderer>().sharedMaterial = Mat("Mouse", new Color(0.85f, 0.2f, 0.15f)); mouse.SetActive(false);
        var drv = fox.AddComponent<QuadrupedDemoDriver>(); drv.animator = anim; drv.rig = rig; drv.mouse = mouse.transform; drv.takeOverPhase = TAKEOVER / (float)CYCLE;

        Vector3 f = rig.Facing, side = Vector3.Cross(Vector3.up, f), h = Vector3.up * rig.HipHeight;
        var cam = Camera.main; var fc = cam.gameObject.AddComponent<QuadrupedFollowCam>(); fc.target = fox.transform;
        fc.offset = side * (5.5f * rig.HipHeight) + h * 1.6f + f * (1.2f * rig.HipHeight);
        cam.transform.position = fox.transform.position + fc.offset; cam.transform.LookAt(fox.transform.position + h * 0.7f + f * (1.2f * rig.HipHeight)); cam.fieldOfView = 40f;
        EditorSceneManager.SaveScene(scene, DIR + "/FoxDemo.unity");
        EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(DIR + "/FoxDemo.unity", true) };
        AssetDatabase.SaveAssets();
        Say("scene saved: " + DIR + "/FoxDemo.unity (press Play)");
    }

    static GameObject Ground()
    {
        var tex = new Texture2D(64, 64, TextureFormat.RGB24, true);
        for (int y = 0; y < 64; y++) for (int x = 0; x < 64; x++)
            tex.SetPixel(x, y, (x < 2 || y < 2) ? new Color(0.20f, 0.20f, 0.22f) : (((x / 32) + (y / 32)) % 2 == 0 ? new Color(0.42f, 0.44f, 0.42f) : new Color(0.37f, 0.39f, 0.37f)));
        tex.Apply(); tex.wrapMode = TextureWrapMode.Repeat; AssetDatabase.CreateAsset(tex, DIR + "/ChaseGround.asset");
        var ground = GameObject.CreatePrimitive(PrimitiveType.Plane); ground.name = "Ground"; ground.transform.localScale = new Vector3(60, 1, 60);
        var gm = Mat("ChaseGround", Color.white, tex); gm.mainTextureScale = new Vector2(300, 300); ground.GetComponent<Renderer>().sharedMaterial = gm;
        return ground;
    }

    /// Height of the hills scene: rolling ground (slopes to about 20 degrees) with small bumps on it, flat where the animal starts.
    public static float HillHeight(float x, float z)
    {
        float hills = 0.42f * Mathf.Sin(x * 0.62f + 0.7f) * Mathf.Cos(z * 0.55f - 0.4f) + 0.22f * Mathf.Sin(x * 0.31f - z * 0.83f + 2f);
        float bumps = 0.10f * (Mathf.PerlinNoise(x * 1.1f + 40f, z * 1.1f + 40f) - 0.5f);
        return (hills + bumps) * Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(0.8f, 3f, Mathf.Sqrt(x * x + z * z)));
    }
    static void Hills()
    {
        var g = Ground(); const int N = 240; const float S = 0.25f; var v = new Vector3[(N + 1) * (N + 1)]; var uv = new Vector2[v.Length]; var t = new int[N * N * 6];
        for (int j = 0; j <= N; j++) for (int i = 0; i <= N; i++) { float x = (i - N / 2) * S, z = (j - N / 2) * S; v[j * (N + 1) + i] = new Vector3(x, HillHeight(x, z), z); uv[j * (N + 1) + i] = new Vector2(x, z) * 0.5f; }
        for (int j = 0, k = 0; j < N; j++) for (int i = 0; i < N; i++) { int a = j * (N + 1) + i, b = a + N + 1; t[k++] = a; t[k++] = b; t[k++] = a + 1; t[k++] = a + 1; t[k++] = b; t[k++] = b + 1; }
        var m = new Mesh { name = "Hills", indexFormat = IndexFormat.UInt32, vertices = v, uv = uv, triangles = t }; m.RecalculateNormals(); m.RecalculateBounds();
        AssetDatabase.CreateAsset(m, DIR + "/Hills.asset"); g.transform.localScale = Vector3.one; g.GetComponent<MeshFilter>().sharedMesh = m; g.GetComponent<MeshCollider>().sharedMesh = m;
        var gm = g.GetComponent<Renderer>().sharedMaterial; var hm = Mat("HillsGround", Color.white, (Texture2D)gm.mainTexture); g.GetComponent<Renderer>().sharedMaterial = hm;
    }

    [MenuItem("MenaProp/Quadruped/Build chase scene")]
    public static void BuildChase() { BuildChase(false); }
    [MenuItem("MenaProp/Quadruped/Build hills scene")]
    public static void BuildHills() { BuildChase(true); }
    static void BuildChase(bool hills)
    {
        string SCENE = hills ? "FoxHills" : "FoxChase";
        string walkPath = Model("walk"), pouncePath = Model("pounce_stand"), trotPath = Model("trot"), sitPath = Model("sit");
        if (walkPath == null || pouncePath == null || trotPath == null || sitPath == null) { Say("need FBX named *walk*, *trot*, *pounce_stand* and *sit* under Assets"); return; }
        if (!AssetDatabase.IsValidFolder(DIR)) AssetDatabase.CreateFolder("Assets", "QuadrupedDemo");
        var walk = Setup(walkPath, "Walk", true, WALK_CYCLE); var trot = Setup(trotPath, "Trot", true, CYCLE); var pounce = Setup(pouncePath, "Pounce", false, 0, STAND_FROM);
        var sit = Setup(sitPath, "Sit", false, 0);
        string liePath = Model("_lie"); var lie = liePath != null ? Setup(liePath, "Lie", false, 0) : null;   // optional, like the gallop
        string lopePath = Model("lope"); var lope = lopePath != null ? Setup(lopePath, "Lope", true, LOPE_CYCLE, LOPE_FROM) : null;   // optional: between trot and gallop
        string gallopPath = Model("gallop"); var gallop = gallopPath != null ? Setup(gallopPath, "Gallop", true, GALLOP_CYCLE, GALLOP_FROM) : null;   // optional
        Say("clips: Walk " + walk.length.ToString("0.00") + " s (loop), Trot " + trot.length.ToString("0.00") + " s (loop, played x" + TROT_RATE + "), Pounce " + pounce.length.ToString("0.00") + " s");
        var ctrl = AnimatorController.CreateAnimatorControllerAtPath(DIR + "/FoxChase.controller");
        ctrl.AddParameter("Pounce", AnimatorControllerParameterType.Trigger); ctrl.AddParameter("Walk", AnimatorControllerParameterType.Trigger);
        ctrl.AddParameter("Gait", AnimatorControllerParameterType.Float);
        ctrl.AddParameter(new AnimatorControllerParameter { name = "Stride", type = AnimatorControllerParameterType.Float, defaultFloat = 1f });
        ctrl.AddParameter(new AnimatorControllerParameter { name = "Dir", type = AnimatorControllerParameterType.Float, defaultFloat = 1f });
        ctrl.AddParameter(new AnimatorControllerParameter { name = "SitDir", type = AnimatorControllerParameterType.Float, defaultFloat = 1f });
        ctrl.AddParameter("Sit", AnimatorControllerParameterType.Trigger); ctrl.AddParameter("Lie", AnimatorControllerParameterType.Trigger); ctrl.AddParameter("SitUp", AnimatorControllerParameterType.Trigger);
        ctrl.AddParameter(new AnimatorControllerParameter { name = "LieDir", type = AnimatorControllerParameterType.Float, defaultFloat = 1f });
        // A standing pose as a clip of the gaits' length: the pounce's last frame, held. Blending a gait with it shortens
        // every step by the same share without changing the rhythm - short quick steps for turning on the spot.
        // (It names the bones by their path: after a change of the skeleton build the scene again.)
        var stand = new AnimationClip { frameRate = 30, name = "Stand" };
        foreach (var b in AnimationUtility.GetCurveBindings(pounce))
            AnimationUtility.SetEditorCurve(stand, b, AnimationCurve.Constant(0f, 1f, AnimationUtility.GetEditorCurve(pounce, b).Evaluate(pounce.length)));
        var ss = AnimationUtility.GetAnimationClipSettings(stand); ss.loopTime = true; AnimationUtility.SetAnimationClipSettings(stand, ss);
        AssetDatabase.CreateAsset(stand, DIR + "/Stand.anim");
        var sm = ctrl.layers[0].stateMachine;
        // Walk and trot in one blend tree: both cycles start with the same front paw and their hind paws are 5 % of a cycle
        // apart, so the tree's own time-matching keeps the steps together while the weight slides from one to the other.
        BlendTree topTree; var sWalk = ctrl.CreateBlendTreeInController("Move", out topTree, 0);
        topTree.blendType = BlendTreeType.Simple1D; topTree.blendParameter = "Stride"; topTree.useAutomaticThresholds = false;
        topTree.AddChild(stand, 0f); var tree = topTree.CreateBlendTreeChild(1f); tree.name = "Gait";
        tree.blendType = BlendTreeType.Simple1D; tree.blendParameter = "Gait"; tree.useAutomaticThresholds = false;
        tree.AddChild(walk, 0f); tree.AddChild(trot, 1f); if (gallop && lope) { tree.AddChild(lope, 2f); tree.AddChild(gallop, 3f); } else if (gallop) tree.AddChild(gallop, 2f);
        var kids = tree.children; kids[1].timeScale = TROT_RATE; tree.children = kids;
        sWalk.speedParameterActive = true; sWalk.speedParameter = "Dir";                 // -1 plays the gaits backwards: backing away
        var sPounce = sm.AddState("Pounce"); sPounce.motion = pounce; sm.defaultState = sWalk;
        var go = sWalk.AddTransition(sPounce); go.hasExitTime = false; go.hasFixedDuration = true; go.duration = 0.25f; go.AddCondition(AnimatorConditionMode.If, 0, "Pounce");
        var back = sPounce.AddTransition(sWalk); back.hasExitTime = false; back.hasFixedDuration = true; back.duration = 0.35f; back.AddCondition(AnimatorConditionMode.If, 0, "Walk");
        // sitting down is the clip forwards, getting up the same clip backwards (SitDir -1); the driver holds it at either end
        var sSit = sm.AddState("Sit"); sSit.motion = sit; sSit.speedParameterActive = true; sSit.speedParameter = "SitDir";
        var toSit = sPounce.AddTransition(sSit); toSit.hasExitTime = false; toSit.hasFixedDuration = true; toSit.duration = 0.3f; toSit.AddCondition(AnimatorConditionMode.If, 0, "Sit");
        if (lie)                                                                         // lying down starts in the seated pose; backwards it ends there, and the sit goes on from its last frame
        {
            var sLie = sm.AddState("Lie"); sLie.motion = lie; sLie.speedParameterActive = true; sLie.speedParameter = "LieDir";
            var down = sSit.AddTransition(sLie); down.hasExitTime = false; down.hasFixedDuration = true; down.duration = 0.15f; down.AddCondition(AnimatorConditionMode.If, 0, "Lie");
            var sitUp = sLie.AddTransition(sSit); sitUp.hasExitTime = false; sitUp.hasFixedDuration = true; sitUp.duration = 0.15f; sitUp.offset = 1f; sitUp.AddCondition(AnimatorConditionMode.If, 0, "SitUp");
        }
        var up = sSit.AddTransition(sWalk); up.hasExitTime = false; up.hasFixedDuration = true; up.duration = 0.35f; up.AddCondition(AnimatorConditionMode.If, 0, "Walk");

        var scene = EditorSceneManager.NewScene(NewSceneSetup.DefaultGameObjects, NewSceneMode.Single); if (hills) Hills(); else Ground();
        var fox = (GameObject)PrefabUtility.InstantiatePrefab(AssetDatabase.LoadAssetAtPath<GameObject>(walkPath)); fox.name = "Fox"; FurSetup(fox); float size = Size(); fox.transform.localScale = Vector3.one * size; if (size != 1f) Say("animal scaled x" + size);
        var anim = fox.GetComponent<Animator>(); if (!anim) anim = fox.AddComponent<Animator>();
        anim.runtimeAnimatorController = ctrl; anim.applyRootMotion = false; anim.cullingMode = AnimatorCullingMode.AlwaysAnimate;
        LegLayers(ctrl, fox, sWalk, stand, tree);
        var rig = fox.AddComponent<QuadrupedRig>(); rig.rootFromPaws = true; rig.footLock = true; rig.lookSpeed = 120f; rig.lookMaxAngle = 70f; rig.maxPull = 0.4f; if (hills) rig.groundMask = 1; rig.Bind();
        Vector3 f = rig.Facing, side = Vector3.Cross(Vector3.up, f); float hip = rig.HipHeight;
        var ball = GameObject.CreatePrimitive(PrimitiveType.Sphere); ball.name = "Ball"; ball.transform.localScale = Vector3.one * 0.22f * hip;
        Object.DestroyImmediate(ball.GetComponent<Collider>()); ball.GetComponent<Renderer>().sharedMaterial = Mat("Ball", new Color(0.9f, 0.25f, 0.15f));
        var bl = ball.AddComponent<QuadrupedBall>(); bl.keySpeed *= size; if (hills) bl.groundMask = 1; ball.transform.position = f * (4.5f * hip) + side * (2.0f * hip) + Vector3.up * 0.11f * hip;
        var idle = fox.AddComponent<QuadrupedIdle>(); idle.rig = rig; idle.weight = 0f; idle.Bind();
        var drv = fox.AddComponent<QuadrupedChaseDriver>(); drv.animator = anim; drv.rig = rig; drv.idle = idle; drv.target = ball.transform; drv.canGallop = gallop != null; drv.canLope = gallop != null && lope != null; drv.legsInSwing = true; if (drv.canLope) { drv.gallopWindUp = 2f; drv.gallopBrake = 10f; drv.gallopTime = 0.1f; drv.gallopTimeOut = 0.1f; }   // 0.1 s changes: half the paws that land and lift again within 0.12 s of a change (49 -> 25 in 30 changes)   // with the lope: open up over 2 s, start braking 10 hip heights out (hardest change of speed 6.3 -> 3.7 m/s2 up, 9.5 -> 4.8 down) drv.canLie = lie != null;
        if (SoftMotionSetup.Add(fox, hills ? 1 : 0)) Say("soft motion: tail, ears, throat, cheeks and belly are on");
        // the squish shader reads the soft masks from the vertex colour (SoftMaskPostprocessor, Assets/Fox and Assets/FoxChase
        // only); an animal from MenaProp carries its paint there instead, so its body keeps the paint material (the springs stay)
        if (!walkPath.StartsWith("Assets/Fox/") && !walkPath.StartsWith("Assets/FoxChase/"))
        {
            var paint = AssetDatabase.LoadAssetAtPath<Material>(DIR + "/FurBody.mat");
            var bodyR = fox.GetComponentsInChildren<SkinnedMeshRenderer>(true).FirstOrDefault(r => !r.name.StartsWith("Fur_"));
            if (paint && bodyR) { bodyR.sharedMaterials = bodyR.sharedMaterials.Select(_ => paint).ToArray(); Say("body: its vertex colour (paint), FurBody.mat"); }
        }
        var cam = Camera.main; var fc = cam.gameObject.AddComponent<QuadrupedFollowCam>(); fc.target = fox.transform; fc.lag = 0.6f;
        fc.offset = -f * (7.5f * hip) + Vector3.up * (5.0f * hip) + side * (2.0f * hip);
        cam.transform.position = fox.transform.position + fc.offset; cam.transform.LookAt(fox.transform.position + f * (1.5f * hip)); cam.fieldOfView = 50f;
        EditorSceneManager.SaveScene(scene, DIR + "/" + SCENE + ".unity");
        var list = EditorBuildSettings.scenes.Where(x => !x.path.EndsWith(SCENE + ".unity")).ToList(); list.Add(new EditorBuildSettingsScene(DIR + "/" + SCENE + ".unity", true));
        EditorBuildSettings.scenes = list.ToArray(); AssetDatabase.SaveAssets();
        Say("scene saved: " + DIR + "/" + SCENE + ".unity (press Play; hold the left mouse button in the Game view to move the ball, or use the arrow keys)");
    }

    public static readonly string[] LEGS = { "arm_left", "arm_right", "leg_left", "leg_right" };
    // One synced layer per leg, masked to that leg's bones, with its own copy of the gait tree driven by "Gait_<leg>".
    // The driver moves a leg's value only while that leg is in the air, so every leg changes gait in its own swing - the
    // way an animal goes from trot to lope - instead of all four being blended at one phase, where a planted paw of one
    // gait meets a lifted paw of the other and lands and lifts again within a few frames.
    static void LegLayers(AnimatorController ctrl, GameObject fox, AnimatorState move, AnimationClip stand, BlendTree gaitTree)
    {
        var all = fox.GetComponentsInChildren<Transform>(true).Where(t => t != fox.transform).ToArray();
        foreach (var leg in LEGS)
        {
            ctrl.AddParameter("Gait_" + leg, AnimatorControllerParameterType.Float);
            var mask = new AvatarMask { name = "Leg_" + leg, transformCount = all.Length };
            for (int i = 0; i < all.Length; i++) { mask.SetTransformPath(i, AnimationUtility.CalculateTransformPath(all[i], fox.transform)); mask.SetTransformActive(i, all[i].name.StartsWith(leg + "_")); }
            AssetDatabase.CreateAsset(mask, DIR + "/Leg_" + leg + ".mask");
            var top = new BlendTree { name = "Move_" + leg, blendType = BlendTreeType.Simple1D, blendParameter = "Stride", useAutomaticThresholds = false, hideFlags = HideFlags.HideInHierarchy };
            AssetDatabase.AddObjectToAsset(top, ctrl); top.AddChild(stand, 0f);
            var g = top.CreateBlendTreeChild(1f); g.name = "Gait_" + leg; g.blendType = BlendTreeType.Simple1D; g.blendParameter = "Gait_" + leg; g.useAutomaticThresholds = false;
            foreach (var ch in gaitTree.children) g.AddChild(ch.motion, ch.threshold);
            var gk = g.children; for (int i = 0; i < gk.Length; i++) gk[i].timeScale = gaitTree.children[i].timeScale; g.children = gk;
            ctrl.AddLayer(new AnimatorControllerLayer { name = "Leg_" + leg, defaultWeight = 1f, avatarMask = mask, syncedLayerIndex = 0, blendingMode = AnimatorLayerBlendingMode.Override, stateMachine = new AnimatorStateMachine() });
            var layers = ctrl.layers; var L = layers[layers.Length - 1];
            foreach (var cs in ctrl.layers[0].stateMachine.states) L.SetOverrideMotion(cs.state, cs.state == move ? (Motion)top : cs.state.motion);
            layers[layers.Length - 1] = L; ctrl.layers = layers;
        }
        AssetDatabase.SaveAssets();
    }

    // Steps the chase scene by hand with the ball put in three places, and measures it.
    public static void BuildChaseAndTest()
    {
        BuildChase();
        var fox = GameObject.Find("Fox"); if (!fox) { Finish(1, "chase_test.txt"); return; }
        var anim = fox.GetComponent<Animator>(); var rig = fox.GetComponent<QuadrupedRig>(); var drv = fox.GetComponent<QuadrupedChaseDriver>();
        var idl = fox.GetComponent<QuadrupedIdle>(); Transform hipsT = fox.GetComponentsInChildren<Transform>().First(x => x.name == "hips"), tailT = fox.GetComponentsInChildren<Transform>().First(x => x.name == "tail_e"), headT = fox.GetComponentsInChildren<Transform>().First(x => x.name == "head");
        var ball = GameObject.Find("Ball").transform; var cam = Camera.main; var fc = cam.GetComponent<QuadrupedFollowCam>();
        foreach (var sk in fox.GetComponentsInChildren<SkinnedMeshRenderer>()) sk.forceMatrixRecalculationPerRender = true;   // or the pictures show the skin of an earlier frame
        float dt = 1f / 30f, hip = rig.HipHeight; string root = Directory.GetParent(Application.dataPath).FullName; int shots = 0;
        for (int pass = 0; pass < 2; pass++)                 // pass 0: no stretch, to read where the clip alone comes down; pass 1: as shipped
        {
            fox.transform.SetPositionAndRotation(Vector3.zero, Quaternion.identity); anim.Rebind(); anim.Update(0f); rig.Bind();
            drv.state = "walk"; drv.pounces = 0; drv.lastMiss = -1f; drv.gait = 0f; float keep = drv.stretch; if (pass == 0) drv.stretch = 0f;
            Vector3 f0 = rig.Facing, s0 = Vector3.Cross(Vector3.up, f0); var prof = new List<string>(); Vector3 lastRoot = Vector3.zero; float jerk = 0f, lastSp = 0f;
            // far ahead; then close beside and behind; then right behind; then far to the side
            // far ahead (then it waits 13 s: the idle is measured); then right under its chest (it has to back away); then close beside and behind; then far to the side
            var spots = new[] { f0 * 14f * hip + s0 * 3.0f * hip, Vector3.zero, f0 * 12.5f * hip + s0 * 5.2f * hip, f0 * 9.0f * hip - s0 * 4.0f * hip };
            Vector3 fromPos = Vector3.zero; float path = 0f, widest = 0f, backed = 0f, idleSlide = 0f; int fromI = 0, upFrom = -1, sitAt = -1, upAt = -1, upDone = -1; var idleHips = new[] { 9f, -9f }; var idleTail = new[] { 9f, -9f };
            Quaternion headRef = Quaternion.identity, lastHead = Quaternion.identity; float seatY = 0f, headTilt = 0f, headSpeed = 0f; var headYaw = new[] { 0f, 0f };
            int lieT = 0; float lieHips = 0f, lieHead = 0f; int spot = 0; ball.position = spots[0] + Vector3.up * 0.11f * hip; int seen = 0, waited = 0; Vector3 trigPos = Vector3.zero, trigF = f0;
            Vector3 lastRoot2 = Vector3.zero; var lastToe = rig.legs.Select(l => l.toe.position).ToArray(); var lastDown = new bool[4]; string worstAt = ""; float slideSum = 0, slideMax = 0, pullMax = 0, turnMax = 0; int slideN = 0; var res = new List<string>(); float lastYaw = 0; bool bad = false;
            for (int i = 0; i < 30 * 70 && spot < spots.Length; i++)
            {
                anim.Update(dt); drv.Step(dt); idl.Apply(dt); rig.Solve(dt);
                if (float.IsNaN(fox.transform.position.x)) bad = true;
                if (drv.state == "sit" || drv.state == "getup")
                {
                    if (sitAt < 0) { sitAt = i; headRef = Quaternion.Inverse(headT.rotation); }
                    if (i - sitAt == 60) { seatY = hipsT.position.y; headRef = Quaternion.Inverse(headT.rotation); }
                    if (i - sitAt > 60 && drv.state == "sit")
                    {
                        Vector3 e = (headT.rotation * headRef).eulerAngles; float ya = Mathf.DeltaAngle(0, e.y), ro = Mathf.Max(Mathf.Abs(Mathf.DeltaAngle(0, e.x)), Mathf.Abs(Mathf.DeltaAngle(0, e.z)));
                        headYaw[0] = Mathf.Min(headYaw[0], ya); headYaw[1] = Mathf.Max(headYaw[1], ya); headTilt = Mathf.Max(headTilt, ro);
                        headSpeed = Mathf.Max(headSpeed, Quaternion.Angle(lastHead, headT.rotation) / dt);
                    }
                    if (drv.state == "getup" && upAt < 0) upAt = i;
                }
                else if (upAt >= 0 && upDone < 0 && drv.state == "walk") upDone = i;
                if (drv.state == "situp" && upFrom < 0) upFrom = i;
                lastHead = headT.rotation;
                if (drv.state == "wait" && waited > 30)
                {
                    Vector3 sd = Vector3.Cross(Vector3.up, rig.Facing); float hx = Vector3.Dot(hipsT.position - fox.transform.position, sd), tx = Vector3.Dot(tailT.position - fox.transform.position, sd), hy = hipsT.position.y;
                    idleHips[0] = Mathf.Min(idleHips[0], hx); idleHips[1] = Mathf.Max(idleHips[1], hx); idleTail[0] = Mathf.Min(idleTail[0], tx); idleTail[1] = Mathf.Max(idleTail[1], tx);
                    idleSlide = Mathf.Max(idleSlide, rig.legs.Max(l => { Vector3 d = l.toe.position - l.lockPos; d.y = 0; return l.planted ? d.magnitude : 0f; }));
                }
                if (drv.dir < -0.3f) backed += Vector3.Dot(lastRoot - fox.transform.position, rig.Facing) > 0 ? (lastRoot - fox.transform.position).magnitude : 0f;
                float sp = (fox.transform.position - lastRoot).magnitude / dt; lastRoot = fox.transform.position;
                if (i > 5 && drv.state == "walk") jerk = Mathf.Max(jerk, Mathf.Abs(sp - lastSp)); lastSp = sp;
                if (pass == 1 && seen == 0 && i % 10 == 0) prof.Add((drv.gait + drv.gallop).ToString("0.0") + ":" + sp.ToString("0.0"));
                float yaw = fox.transform.eulerAngles.y; turnMax = Mathf.Max(turnMax, Mathf.Abs(Mathf.DeltaAngle(lastYaw, yaw)) / dt); lastYaw = yaw;
                path += (fox.transform.position - lastRoot2).magnitude; lastRoot2 = fox.transform.position;
                if (drv.state == "walk") { Vector3 tb = ball.position - fox.transform.position; tb.y = 0; widest = Mathf.Max(widest, tb.magnitude); }
                if (drv.pounces > seen)
                {
                    seen = drv.pounces; trigPos = fox.transform.position; trigF = rig.Facing; Vector3 st0 = ball.position - fromPos; st0.y = 0;
                    res.Add("ball " + (st0.magnitude / hip).ToString("0.0") + " hip heights away: " + ((i - fromI) * dt).ToString("0.0") + " s, walked " + (path / hip).ToString("0.0") + ", never further than " + (widest / hip).ToString("0.0"));
                }
                for (int k = 0; k < 4; k++)
                {
                    var L = rig.legs[k]; Vector3 d = L.toe.position - lastToe[k]; d.y = 0; pullMax = Mathf.Max(pullMax, L.pull.magnitude);
                    if (i > 30 && L.planted && lastDown[k]) { slideSum += d.magnitude; if (d.magnitude > slideMax) { slideMax = d.magnitude; worstAt = (i * dt).ToString("0.0") + " s, " + drv.state + ", " + L.name + ", gait " + drv.gait.ToString("0.0") + " stride " + drv.stride.ToString("0.0") + " dir " + drv.dir.ToString("0.0"); } slideN++; }
                    lastToe[k] = L.toe.position; lastDown[k] = L.planted;
                }
                if (pass == 1 && (i % 45 == 20) && shots < 24)
                {
                    cam.transform.position = fox.transform.position + fc.offset;
                    var rt = new RenderTexture(640, 360, 24); cam.targetTexture = rt; cam.Render(); RenderTexture.active = rt;
                    var img = new Texture2D(640, 360, TextureFormat.RGB24, false); img.ReadPixels(new Rect(0, 0, 640, 360), 0, 0); img.Apply();
                    File.WriteAllBytes(Path.Combine(root, "chase_shot_" + (shots++).ToString("00") + ".png"), img.EncodeToPNG()); cam.targetTexture = null; RenderTexture.active = null;
                }
                if (drv.state == "lie") { lieT++; lieHips = hipsT.position.y; lieHead = headT.position.y; }
                if (drv.state == "wait" || drv.state == "sit" || drv.state == "lie")
                {
                    if (waited == 0)
                    {
                        Vector3 paws = Vector3.zero; int n = 0; foreach (var L in rig.legs) if (L.name.StartsWith("arm_")) { paws += L.toe.position; n++; }
                        res[res.Count - 1] += ": paws " + (drv.lastMiss * 100).ToString("0") + " cm from the ball, came down " + drv.landedAhead.ToString("0.00") + " hip heights ahead of where it set off";
                    }
                    if (++waited > (spot == 0 ? 520 : 20)) { waited = 0; spot++; if (spot < spots.Length) { ball.position = (spot == 1 ? fox.transform.position + rig.Facing * 0.3f * hip : spots[spot]) + Vector3.up * 0.11f * hip; fromPos = fox.transform.position; path = 0f; widest = 0f; fromI = i; } }
                }
            }
            drv.stretch = keep;
            if (pass == 1) Say("   idle while waiting 12 s: pelvis sways " + ((idleHips[1] - idleHips[0]) * 100).ToString("0.0") + " cm side to side, tail tip " + ((idleTail[1] - idleTail[0]) * 100).ToString("0.0") + " cm, a planted paw at most " + (idleSlide * 100).ToString("0.00") + " cm from where it stands | backed away " + (backed * 100).ToString("0") + " cm in all");
            if (pass == 1) Say("   sitting: pelvis " + (seatY * 100).ToString("0") + " cm above the ground (standing " + (hip * 100).ToString("0") + "); head while seated turns " + headYaw[0].ToString("0") + " .. " + headYaw[1].ToString("0") + " deg, tips up to " + headTilt.ToString("0") + " deg, fastest " + headSpeed.ToString("0") + " deg/s; got up in " + ((upDone - upAt) * dt).ToString("0.0") + " s");
            if (pass == 1) Say("   lying for " + (lieT * dt).ToString("0.0") + " s: pelvis bone " + (lieHips * 100).ToString("0") + " cm, head " + (lieHead * 100).ToString("0") + " cm above the ground; from lying to walking " + ((upDone - upFrom) * dt).ToString("0.0") + " s");
            if (pass == 1) Say("   to the first ball, every 10 frames, gait:speed m/s  " + string.Join(" ", prof) + " | biggest change of speed between two frames while moving " + jerk.ToString("0.00") + " m/s");
            Say((pass == 0 ? "NO STRETCH " : "AS SHIPPED ") + "pounces " + drv.pounces + (bad ? " NaN!" : "") + " | " + string.Join(" | ", res));
            Say("   planted paws slide " + (slideN > 0 ? slideSum / slideN * 100 : 0).ToString("0.00") + " cm/frame on average, " + (slideMax * 100).ToString("0.00") + " worst (" + worstAt + ") | largest pull on a locked paw " + (pullMax * 100).ToString("0") + " cm | fastest turn " + turnMax.ToString("0") + " deg/s");
        }
        EditorSceneManager.OpenScene(DIR + "/FoxChase.unity");
        Finish(0, "chase_test.txt");
    }

    // Straight run, the ball 1000 hip heights ahead and still; every 2.9 s the gallop is called off and on again (16 times
    // each way). Measures what a planted paw is dragged while the gaits blend, per change, and the pelvis' jolt.
    public static void GallopChangesAndTest()
    {
        QuadrupedDemoBuilder.BuildChase(); var fox = GameObject.Find("Fox"); var anim = fox.GetComponent<Animator>(); var rig = fox.GetComponent<QuadrupedRig>(); var drv = fox.GetComponent<QuadrupedChaseDriver>(); var idl = fox.GetComponent<QuadrupedIdle>(); var ball = GameObject.Find("Ball").transform;
        foreach (var c in fox.GetComponents<SpringChain>()) c.enabled = false; var so = fox.GetComponent<SoftSpots>(); if (so) so.enabled = false;
        
        var hipsT = fox.GetComponentsInChildren<Transform>().First(x => x.name == "hips"); Vector3 hp0 = Vector3.zero, hv0 = Vector3.zero; float accDrop = 0f, accRun = 0f;
        var drops = new System.Collections.Generic.List<float>(); float cur = 0f;
        anim.Rebind(); anim.Update(0f); rig.Bind(); drv.state = "walk"; float hip = rig.HipHeight, dt = 1f / 30f; float within = drv.gallopWithin, beyond = drv.gallopBeyond;
        var last = rig.legs.Select(l => l.toe.position).ToArray(); var was = new bool[4]; float inMax = 0, outMax = 0, inSum = 0, outSum = 0; int inN = 0, outN = 0, ins = 0, outs = 0; bool prevOn = false; float lastChange = -9f, delay = 0f, asked = -1f; float t = 0;
        for (int i = 0; i < 30 * 90; i++, t += dt) {
          // ball always far ahead and still; every 2.9 s the drop-back distance flips between huge (trot) and normal (gallop)
          if (i == 0) ball.position = fox.transform.position + rig.Facing * 1000f * hip + Vector3.up * 0.11f * hip;
          bool wantTrot = (int)(t / 2.9f) % 2 == 1; drv.gallopWithin = wantTrot ? 5000f : within; drv.gallopBeyond = wantTrot ? 6000f : beyond;
          anim.Update(dt); drv.Step(dt); idl.Apply(dt); rig.Solve(dt);
          bool on = drv.gallop > 0.5f; if (on != prevOn) { if (on) { ins++; } else { outs++; } lastChange = t; prevOn = on; }
          if (!wantTrot && cur > 0f) { drops.Add(cur); cur = 0f; }
          Vector3 hv = (hipsT.position - hp0) / dt; float acc = (hv - hv0).magnitude / dt; if (i > 60) { if (drv.gallop > 0.02f && drv.gallop < 0.98f && wantTrot) accDrop = Mathf.Max(accDrop, acc); else if (drv.gallop >= 0.98f) accRun = Mathf.Max(accRun, acc); } hp0 = hipsT.position; hv0 = hv;
          bool changing = drv.gallop > 0.02f && drv.gallop < 0.98f; bool goingIn = drv.gallop > 0.02f && wantTrot == false;
          for (int k = 0; k < 4; k++) { var L = rig.legs[k]; Vector3 d = L.toe.position - last[k]; d.y = 0; float s = d.magnitude;
            if (t > 2f && L.planted && was[k] && changing) { if (!wantTrot) { inMax = Mathf.Max(inMax, s); inSum += s; inN++; } else { outMax = Mathf.Max(outMax, s); outSum += s; outN++; cur += s; } }
            last[k] = L.toe.position; was[k] = L.planted; } }
        drops.Sort(); Say("GALLOP CHANGES out time " + drv.gallopTimeOut.ToString("0.00") + " drag per drop cm: median " + (drops.Count > 0 ? drops[drops.Count / 2] * 100 : 0).ToString("0.0") + " max " + (drops.Count > 0 ? drops[drops.Count - 1] * 100 : 0).ToString("0.0") + " | " + drv.gallopGateOut.x.ToString("0.00") + "-" + drv.gallopGateOut.y.ToString("0.00") + " | into gallop " + ins + "x: worst " + (inMax * 100).ToString("0.0") + " cm/frame, mean " + (inN > 0 ? inSum / inN * 100 : 0).ToString("0.00") + " | out of gallop " + outs + "x: worst " + (outMax * 100).ToString("0.0") + ", mean " + (outN > 0 ? outSum / outN * 100 : 0).ToString("0.00") + " | pelvis accel worst during drops " + accDrop.ToString("0") + " m/s2, in full gallop " + accRun.ToString("0") + (float.IsNaN(fox.transform.position.x) ? " NaN!" : ""));
        
        EditorSceneManager.OpenScene(DIR + "/FoxChase.unity");
        Finish(0, "gallop_test.txt");
    }

    // The hills: the ball is led round over them; how well do paws and body keep to the ground?
    public static void BuildHillsAndTest()
    {
        BuildHills(); Physics.SyncTransforms();
        var fox = GameObject.Find("Fox"); if (!fox) { Finish(1, "hills_test.txt"); return; }
        var anim = fox.GetComponent<Animator>(); var rig = fox.GetComponent<QuadrupedRig>(); var drv = fox.GetComponent<QuadrupedChaseDriver>(); var idl = fox.GetComponent<QuadrupedIdle>(); var ball = GameObject.Find("Ball").transform;
        Transform hipsT = fox.GetComponentsInChildren<Transform>().First(x => x.name == "hips"), chestT = fox.GetComponentsInChildren<Transform>().First(x => x.name == "spine_c");
        anim.Rebind(); anim.Update(0f); rig.Bind(); drv.state = "walk"; float hip = rig.HipHeight, dt = 1f / 30f, slope = 0f, slide = 0f, tiltErr = 0f, jolt = 0f, lastY = 0f, lastV = 0f; int n = 0, tn = 0, pounced = 0;
        var off = new List<float>(); var last = rig.legs.Select(l => l.toe.position).ToArray(); var was = new bool[4]; var missed = new List<float>(); bool bad = false; var joltAll = new List<float>(); string worst = ""; float worstOff = 0f, basePitch = 0f; int bn = 0;
        for (int i = 0; i < 30 * 60; i++)
        {
            // 0-40 s the ball keeps ahead on a wide figure of eight, then it lies still on a slope for the pounce and the sit
            float a = Mathf.Min(i, 1200) * dt * 0.13f; Vector3 b = new Vector3(9f * Mathf.Sin(a * 2f + 0.6f), 0f, 9f * Mathf.Sin(a + 0.3f)) * 1.2f; b.y = HillHeight(b.x, b.z) + 0.11f * hip; ball.position = b;
            anim.Update(dt); drv.Step(dt); idl.Apply(dt); rig.Solve(dt); if (float.IsNaN(fox.transform.position.x)) { bad = true; break; }
            for (int k = 0; k < 4; k++)
            {
                var L = rig.legs[k]; Vector3 p = L.toe.position, d = p - last[k]; d.y = 0; float o = p.y - HillHeight(p.x, p.z) - L.restBall;
                if (i > 60 && L.planted && was[k] && drv.state == "walk") { off.Add(o); slide = Mathf.Max(slide, d.magnitude); if (Mathf.Abs(o) > Mathf.Abs(worstOff)) { worstOff = o; worst = L.name + " at " + (i * dt).ToString("0.0") + " s"; } }
                last[k] = p; was[k] = L.planted;
            }
            Vector3 f = rig.Facing, r = fox.transform.position, f1 = r + f * 0.55f * hip, r1 = r - f * 0.45f * hip; float ground = Mathf.Atan2(HillHeight(f1.x, f1.z) - HillHeight(r1.x, r1.z), hip) * Mathf.Rad2Deg;
            Vector3 bd = chestT.position - hipsT.position; float body = Mathf.Atan2(bd.y, new Vector2(bd.x, bd.z).magnitude) * Mathf.Rad2Deg; if (i > 5 && i < 25) { basePitch += body; bn++; }
            if (i > 60 && drv.state == "walk") { slope = Mathf.Max(slope, Mathf.Abs(ground)); tiltErr += Mathf.Abs(body - basePitch / bn - ground); tn++; float y = hipsT.position.y, v = (y - lastY) / dt; if (n++ > 1) joltAll.Add(Mathf.Abs(v - lastV) / dt); lastY = y; lastV = v; } else n = 0;
            if (drv.pounces > pounced && drv.lastMiss >= 0f) { pounced = drv.pounces; missed.Add(drv.lastMiss); }
        }
        off.Sort(); joltAll.Sort(); jolt = joltAll.Count > 0 ? joltAll[(int)(joltAll.Count * 0.95f)] : 0f;
        Say("HILLS " + (bad ? "NaN! " : "") + "steepest under the body " + slope.ToString("0") + " deg | planted paws against the ground (cm): lowest 2% " + (off[(int)(off.Count * 0.02f)] * 100).ToString("0.0") + ", middle " + (off[off.Count / 2] * 100).ToString("0.0") + ", highest 2% " + (off[(int)(off.Count * 0.98f)] * 100).ToString("0.0") + ", worst " + (worstOff * 100).ToString("0.0") + " (" + worst + ")");
        Say("HILLS planted paws slide at most " + (slide * 100).ToString("0.00") + " cm/frame | body against the slope: " + (tiltErr / Mathf.Max(1, tn)).ToString("0.0") + " deg off on average | pelvis acceleration up-down, 95%: " + jolt.ToString("0.0") + " m/s2 | pounces landed " + missed.Count + ": " + string.Join(", ", missed.Select(x => (x * 100).ToString("0") + " cm")) + " | ends in " + drv.state + ", pelvis " + ((hipsT.position.y - HillHeight(hipsT.position.x, hipsT.position.z)) * 100).ToString("0") + " cm above the ground");
        EditorSceneManager.OpenScene(DIR + "/FoxHills.unity"); Finish(0, "hills_test.txt");
    }

    // Opens the demo scene (for starting the editor straight into it: -executeMethod QuadrupedDemoBuilder.OpenDemo).
    [MenuItem("MenaProp/Quadruped/Open demo scene")]
    public static void OpenDemo()
    {
        if (File.Exists(DIR + "/FoxDemo.unity")) EditorSceneManager.OpenScene(DIR + "/FoxDemo.unity"); else Build();
    }

    // Steps the scene by hand, as Play would, and measures what should be true of it.
    public static void BuildAndTest()
    {
        Build();
        var fox = GameObject.Find("Fox"); if (!fox) { Finish(1); return; }
        var anim = fox.GetComponent<Animator>(); var rig = fox.GetComponent<QuadrupedRig>(); var drv = fox.GetComponent<QuadrupedDemoDriver>();
        Transform hips = fox.GetComponentsInChildren<Transform>().First(t => t.name == "hips");
        anim.Rebind(); anim.Update(0f); rig.Bind(); Vector3 f = rig.Facing; float dt = 1f / 30f, hip = rig.HipHeight;
        Vector3 lastHips = hips.position, takePos = Vector3.zero; var lastToe = rig.legs.Select(l => l.toe.position).ToArray(); var lastDown = new bool[4];
        float minV = 9f, slideSum = 0f, slideMax = 0f; int slideN = 0, lastPounces = 0; bool measured = false, shotSpot = false; int entered = 0, tookAt = 0, shots = 0; var vel = new List<string>(); var miss = new List<string>(); var states = new HashSet<string>();
        for (int i = 0; i < 30 * 24; i++)
        {
            anim.Update(dt); drv.Step(dt); rig.Solve(dt);
            int since = drv.pounces > 0 ? i - tookAt : -1;
            if (i == 45 || (drv.pounces == 1 && (since == 14 || since == 24 || since == 60)) || (drv.pounces == 0 && drv.mouse.gameObject.activeSelf && !shotSpot))
            {
                if (drv.pounces == 0 && i != 45) shotSpot = true;
                var cam = Camera.main; var fc = cam.GetComponent<QuadrupedFollowCam>();
        foreach (var sk in fox.GetComponentsInChildren<SkinnedMeshRenderer>()) sk.forceMatrixRecalculationPerRender = true;   // or the pictures show the skin of an earlier frame cam.transform.position = fox.transform.position + fc.offset;
                var rt = new RenderTexture(960, 540, 24); cam.targetTexture = rt; cam.Render(); RenderTexture.active = rt;
                var img = new Texture2D(960, 540, TextureFormat.RGB24, false); img.ReadPixels(new Rect(0, 0, 960, 540), 0, 0); img.Apply();
                File.WriteAllBytes(Path.Combine(Directory.GetParent(Application.dataPath).FullName, "demo_shot_" + (shots++) + ".png"), img.EncodeToPNG());
                cam.targetTexture = null; RenderTexture.active = null; Object.DestroyImmediate(rt); Object.DestroyImmediate(img);
            }
            var st = anim.GetCurrentAnimatorStateInfo(0); states.Add(st.IsName("Trot") ? "Trot" : st.IsName("Pounce") ? "Pounce" : "?");
            float v = Vector3.Dot(hips.position - lastHips, f); lastHips = hips.position;
            if (i > 40) { minV = Mathf.Min(minV, v); }
            if (drv.pounces > lastPounces) { tookAt = i; lastPounces = drv.pounces; takePos = fox.transform.position; measured = false; vel.Add("|"); }
            if (st.IsName("Pounce") && st.normalizedTime < 0.02f) entered++;
            if (drv.pounces > 0 && vel.Count < 400 && st.IsName("Pounce") && st.normalizedTime < 0.30f) vel.Add((v * 100).ToString("0"));
            if (drv.pounces > 0 && !measured && drv.lastMiss >= 0f)
            {
                measured = true; Vector3 paws = Vector3.zero; int n = 0;
                foreach (var L in rig.legs) if (L.name.StartsWith("arm_")) { paws += L.toe.position; n++; }
                miss.Add((drv.lastMiss * 100).ToString("0") + " cm off (paws " + (Vector3.Dot(paws / n - takePos, f) / hip).ToString("0.00") + " hip heights ahead of the take-over place)");
            }
            for (int k = 0; k < 4; k++)
            {
                var L = rig.legs[k]; Vector3 d = L.toe.position - lastToe[k]; d.y = 0;
                if (i > 40 && L.planted && lastDown[k]) { slideSum += d.magnitude; slideMax = Mathf.Max(slideMax, d.magnitude); slideN++; }
                lastToe[k] = L.toe.position; lastDown[k] = L.planted;
            }
        }
        Say("24 s stepped: states seen " + string.Join("+", states) + ", pounces " + drv.pounces + " (Pounce state entered for " + entered + " frames at its start), travelled " + Vector3.Dot(fox.transform.position, f).ToString("0.0") + " m (root) ");
        Say("hips forward speed never below " + (minV * 100).ToString("0.0") + " cm/frame (after the first second)");
        Say("planted paws slide " + (slideN > 0 ? slideSum / slideN * 100 : 0).ToString("0.00") + " cm/frame on average, " + (slideMax * 100).ToString("0.00") + " worst");
        Say("landing: " + string.Join("; ", miss));
        Say("hips cm/frame through each take-off: " + string.Join(" ", vel));
        // The stepped scene is NOT saved: it holds the animal mid-stride, the mouse where it last was and the rig's locks.
        EditorSceneManager.OpenScene(DIR + "/FoxDemo.unity");
        Finish(0);
    }
    static void Finish(int code, string file = "demo_test.txt")
    {
        File.WriteAllText(Path.Combine(Directory.GetParent(Application.dataPath).FullName, file), log.ToString());
        if (Application.isBatchMode) EditorApplication.Exit(code);
    }
}

// When the project holds a file build_chase.flag next to Assets, the chase scene is built as soon as the scripts have
// compiled, and the file is removed. This lets a tool outside the editor ask an open editor to build the scene.
[InitializeOnLoad]
public static class QuadrupedAutoBuild
{
    static QuadrupedAutoBuild()
    {
        EditorApplication.delayCall += () =>
        {
            string flag = Path.Combine(Directory.GetParent(Application.dataPath).FullName, "build_chase.flag");
            if (!File.Exists(flag) || EditorApplication.isPlayingOrWillChangePlaymode || Application.isBatchMode) return;
            File.Delete(flag); QuadrupedDemoBuilder.BuildChase();
        };
    }
}
