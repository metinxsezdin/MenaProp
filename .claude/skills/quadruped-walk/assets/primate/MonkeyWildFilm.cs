// test only (sandbox_primate): adds ClimbableTree to the ForestGlade hero tree prefabs, then films the wild P2 monkey
// (MonkeyWild) in ForestGlade.unity: rests in a hero tree, climbs down, wanders, climbs back. Scene is not saved.
// Batch: -executeMethod MonkeyWildFilm.Film   -> film_wild/*.jpg
using System.IO; using System.Linq;
using UnityEngine; using UnityEditor; using UnityEditor.SceneManagement;
public static class MonkeyWildFilm
{
    const string D = "Assets/MonkeyP2"; const int FPS = 30;
    static void Log(string s) { Debug.Log("MONKEYWILD " + s); }

    [MenuItem("Monkey/Add ClimbableTree to ForestGlade hero trees")]
    public static void SetupTrees()
    {
        foreach (var path in new[] { "Assets/ForestGlade/Prefabs/HeroTree_Left_T11.prefab", "Assets/ForestGlade/Prefabs/HeroTree_Right_T13.prefab" })
        {
            var root = PrefabUtility.LoadPrefabContents(path);
            var ct = root.GetComponent<ClimbableTree>(); if (!ct) ct = root.AddComponent<ClimbableTree>();
            ct.trunkMesh = null; ct.sliceStep = 0.3f; ct.seedHeight = 1.5f; ct.maxRadius = 2.5f; ct.minRadius = 0.08f; ct.Fit();
            string s = path + " mesh " + (ct.trunkMesh ? ct.trunkMesh.name : "none") + " slices " + ct.Count + " climb " + ct.climbBottom + ".." + ct.climbTop;
            for (int i = 0; i < ct.Count; i += 2) { ct.Sample(i, out var p, out var ax, out var r); s += $"\n  {i} y {p.y:0.00} r {r:0.000} ax {ax.x:0.00},{ax.y:0.00},{ax.z:0.00}"; }
            Log(s);
            PrefabUtility.SaveAsPrefabAsset(root, path); PrefabUtility.UnloadPrefabContents(root);
        }
    }

    static AnimationClip Clip(string file, bool loop)
    {
        string p = D + "/" + file; var imp = (ModelImporter)AssetImporter.GetAtPath(p);
        imp.animationType = ModelImporterAnimationType.Generic; imp.materialImportMode = ModelImporterMaterialImportMode.None;
        var cl = imp.defaultClipAnimations; foreach (var c in cl) c.loopTime = loop; imp.clipAnimations = cl; imp.SaveAndReimport();
        return AssetDatabase.LoadAllAssetsAtPath(p).OfType<AnimationClip>().First(c => !c.name.StartsWith("__preview"));
    }

    static void BridgeProbe(MonkeyWild w)
    {
        foreach (var r in Object.FindObjectsByType<MeshRenderer>(FindObjectsSortMode.None))
        {
            if (!r.name.ToLower().Contains("bridge")) continue;
            var b = r.bounds; Vector3 ax = b.size.x > b.size.z ? Vector3.right : Vector3.forward; float half = Mathf.Max(b.size.x, b.size.z) * 0.5f + 1.0f;
            Vector3 a = b.center - ax * half, c = b.center + ax * half;
            bool sa = UnityEngine.AI.NavMesh.SamplePosition(a, out var ha, 2f, -1), sc = UnityEngine.AI.NavMesh.SamplePosition(c, out var hc, 2f, -1), sm = UnityEngine.AI.NavMesh.SamplePosition(b.center + Vector3.up * b.extents.y, out var hm, 1.5f, -1);
            string s = "BRIDGE " + r.name + " bounds " + b.center + " size " + b.size + " endA " + sa + " endB " + sc + " navmesh on top " + sm + (sm ? " y " + hm.position.y.ToString("0.00") : "");
            if (sa && sc)
            {
                var path = new UnityEngine.AI.NavMeshPath(); UnityEngine.AI.NavMesh.CalculatePath(ha.position, hc.position, -1, path);
                float len = 0, maxY = -99; for (int i = 1; i < path.corners.Length; i++) len += Vector3.Distance(path.corners[i - 1], path.corners[i]);
                foreach (var q in path.corners) maxY = Mathf.Max(maxY, q.y);
                s += " path " + path.status + " len " + len.ToString("0.0") + " straight " + Vector3.Distance(ha.position, hc.position).ToString("0.0") + " maxY " + maxY.ToString("0.00");
            }
            Log(s);
            // walk a line across the bridge in both axes: ground height profile (step sizes) and top->bank connectivity
            var lb = r.localBounds; var tr = r.transform;
            Vector3 la = lb.size.x > lb.size.z ? Vector3.right : Vector3.forward;
            Vector3 lax = Vector3.ProjectOnPlane(tr.TransformDirection(la), Vector3.up).normalized;
            Vector3 cc = tr.TransformPoint(lb.center); float span = Vector3.Distance(tr.TransformPoint(lb.center - Vector3.Scale(la, lb.extents)), tr.TransformPoint(lb.center + Vector3.Scale(la, lb.extents))) * 0.5f;
            Log("bridge axis " + lax + " half span " + span.ToString("0.0"));
            b = new Bounds(cc, new Vector3(span * 2, b.size.y, span * 2));
            foreach (var dir in new[] { lax })
            {
                string prof = "PROFILE " + (dir == Vector3.right ? "x" : "z") + ":"; float last = float.NaN, maxStep = 0;
                for (float u = -Mathf.Max(b.extents.x, b.extents.z) - 1.5f; u <= Mathf.Max(b.extents.x, b.extents.z) + 1.5f; u += 0.25f)
                {
                    var o = b.center + dir * u + Vector3.up * 6f;
                    if (Physics.Raycast(o, Vector3.down, out var h, 15f)) { if (!float.IsNaN(last)) maxStep = Mathf.Max(maxStep, h.point.y - last); last = h.point.y; prof += " " + h.point.y.ToString("0.00") + (h.collider.name.ToLower().Contains("bridge") ? "b" : ""); }
                }
                Log(prof + " | max step up " + maxStep.ToString("0.00"));
            }
            {   // ends along the real axis
                bool ea = UnityEngine.AI.NavMesh.SamplePosition(cc - lax * (span + 1.5f), out var ka, 3f, -1), eb = UnityEngine.AI.NavMesh.SamplePosition(cc + lax * (span + 1.5f), out var kb, 3f, -1);
                if (ea && eb) { var pth = new UnityEngine.AI.NavMeshPath(); UnityEngine.AI.NavMesh.CalculatePath(ka.position, kb.position, -1, pth); float mY = -99; foreach (var q in pth.corners) mY = Mathf.Max(mY, q.y); Log("AXIS path " + ka.position + " -> " + kb.position + " " + pth.status + " corners " + pth.corners.Length + " maxY " + mY.ToString("0.00")); }
                else Log("AXIS ends on navmesh " + ea + " " + eb);
            }
            if (sm) foreach (var e in new[] { ha.position, hc.position })
            { var pth = new UnityEngine.AI.NavMeshPath(); UnityEngine.AI.NavMesh.CalculatePath(hm.position, e, -1, pth); Log("top -> bank " + e + " " + pth.status); }
        }
    }

    [MenuItem("Monkey/Film Wild Monkey (ForestGlade)")]
    public static void Film()
    {
        SetupTrees(); if (System.Environment.GetCommandLineArgs().Contains("-treesOnly")) return;
        var climb = Clip("climb_p2.fbx", true);
        var walk = AssetDatabase.LoadAllAssetsAtPath(D + "/walk_p2w.fbx").OfType<AnimationClip>().First(c => !c.name.StartsWith("__preview"));
        Log("clips climb " + climb.length + " walk " + walk.name + " " + walk.length);
        // render with the glade's own URP asset (HDR, tonemapping, AO, haze); the sandbox one made the canopy flat and glowing
        var oldRP = UnityEngine.Rendering.GraphicsSettings.defaultRenderPipeline; var oldQRP = QualitySettings.renderPipeline;
        var gladeRP = AssetDatabase.LoadAssetAtPath<UnityEngine.Rendering.RenderPipelineAsset>("Assets/ForestGlade/Settings/Beach/Glade_MobileRP.asset");
        if (gladeRP) { UnityEngine.Rendering.GraphicsSettings.defaultRenderPipeline = gladeRP; QualitySettings.renderPipeline = gladeRP; Log("pipeline " + gladeRP.name); }
        try { FilmScene(climb, walk); }
        finally { UnityEngine.Rendering.GraphicsSettings.defaultRenderPipeline = oldRP; QualitySettings.renderPipeline = oldQRP; }
    }

    static void FilmScene(AnimationClip climb, AnimationClip walk)
    {
        var scene = EditorSceneManager.OpenScene("Assets/ForestGlade/ForestGlade.unity", OpenSceneMode.Single);
        // ground needs a collider for the monkey's feet (test: added here, scene not saved)
        // everything solid (ground, rocks, roots, logs) gets a collider so the feet stand on it; foliage, grass and glow cards do not
        int nc = 0;
        foreach (var mf in Object.FindObjectsByType<MeshFilter>(FindObjectsSortMode.None))
        {
            var r = mf.GetComponent<MeshRenderer>(); if (!r || !mf.sharedMesh || mf.GetComponent<Collider>()) continue;
            var m = r.sharedMaterial; string sh = m && m.shader ? m.shader.name : "";
            string nm = mf.name.ToLower();
            if (sh.Contains("Foliage") || sh.Contains("LightFx") || sh.Contains("Sky") || nm.Contains("crown") || nm.Contains("grass") || nm.Contains("tuft") || nm.Contains("glow") || nm.Contains("fern") || nm.Contains("flower")) continue;
            if (r.bounds.size.magnitude < 0.4f) continue;
            mf.gameObject.AddComponent<MeshCollider>(); nc++;
        }
        Log("colliders added " + nc);
        // the package has no water shader (magenta): stand-in water, and a collider so the monkey sees it
        foreach (var r in Object.FindObjectsByType<MeshRenderer>(FindObjectsSortMode.None))
            if (r.name.Contains("Stream") || r.name.Contains("Water"))
            {
                if (r.sharedMaterial && (!r.sharedMaterial.shader || !r.sharedMaterial.shader.isSupported || r.sharedMaterial.shader.name.Contains("Error")))
                { var wm = new Material(Shader.Find("Universal Render Pipeline/Lit")) { color = new Color(0.25f, 0.45f, 0.5f) }; wm.SetFloat("_Smoothness", 0.9f); r.sharedMaterial = wm; }
                if (!r.GetComponent<Collider>()) r.gameObject.AddComponent<MeshCollider>(); Log("water " + r.name + " " + (r.sharedMaterial ? r.sharedMaterial.shader.name : "no material"));
            }
        foreach (var r in Object.FindObjectsByType<Renderer>(FindObjectsInactive.Include, FindObjectsSortMode.None))
        {   // any material whose shader is missing from the package -> plain stand-in (water-coloured), collider so the monkey avoids it
            var ms = r.sharedMaterials; bool bad = false;
            for (int i = 0; i < ms.Length; i++) if (!ms[i] || (!ms[i].shader || ms[i].shader.name == "Hidden/InternalErrorShader")) { bad = true; var wm = new Material(Shader.Find("Universal Render Pipeline/Lit")) { color = new Color(0.25f, 0.45f, 0.5f) }; wm.SetFloat("_Smoothness", 0.9f); ms[i] = wm; }
            if (bad) { r.sharedMaterials = ms; Log("missing shader on " + r.name); if (r is MeshRenderer && !r.GetComponent<Collider>()) r.gameObject.AddComponent<MeshCollider>(); }
        }
        var sky = RenderSettings.skybox; Log("skybox " + (sky ? sky.name + " / " + sky.shader.name + " supported " + sky.shader.isSupported : "none"));
        foreach (var r in Object.FindObjectsByType<Renderer>(FindObjectsInactive.Include, FindObjectsSortMode.None))
            foreach (var m in r.sharedMaterials) if (m && m.shader && !m.shader.isSupported) Log("unsupported " + r.name + " " + m.shader.name);
        if (System.Environment.GetCommandLineArgs().Contains("-probe")) return;
        var trees = Object.FindObjectsByType<ClimbableTree>(FindObjectsSortMode.None);
        foreach (var t in trees) { t.Fit(); Log("tree " + t.name + " base " + t.GroundBase + " slices " + t.Count); }
        var tree = System.Environment.GetCommandLineArgs().Contains("-right") ? trees.OrderBy(t => t.name).Last() : trees.OrderBy(t => t.name).First();   // -right: the hero tree nearer the middle of the level camera's view

        var mk = (GameObject)PrefabUtility.InstantiatePrefab(AssetDatabase.LoadAssetAtPath<GameObject>(D + "/climb_p2.fbx")); mk.name = "MonkeyWild";
        var an = mk.GetComponent<Animator>(); if (an) Object.DestroyImmediate(an);
        var cam0 = Camera.main;
        Vector3 toCam = cam0 ? Vector3.ProjectOnPlane(cam0.transform.position - tree.GroundBase, Vector3.up).normalized : Vector3.back;
        mk.transform.position = tree.GroundBase + toCam;   // starts on the side of the trunk facing the camera
        var fa = mk.AddComponent<P2FurAttach>(); fa.enabled = false;
        fa.furModel = AssetDatabase.LoadAssetAtPath<GameObject>("Assets/MonkeyP2Fur/MonkeyP2_Fur.fbx");
        fa.body = AssetDatabase.LoadAssetAtPath<Material>("Assets/MonkeyP2Fur/MonkeyP2_Body.mat");
        fa.cards = AssetDatabase.LoadAssetAtPath<Material>("Assets/MonkeyP2Fur/MonkeyP2_FurCards_Strands.mat");
        fa.fins = AssetDatabase.LoadAssetAtPath<Material>("Assets/MonkeyP2Fur/MonkeyP2_FurFins.mat"); fa.enabled = true;
        foreach (var smr in mk.GetComponentsInChildren<SkinnedMeshRenderer>(true)) { smr.forceMatrixRecalculationPerRender = true; smr.updateWhenOffscreen = true; }
        { var g0 = mk.AddComponent<MonkeyTrunkGrip>(); g0.applyInLateUpdate = false; Log("PALM bind " + g0.PalmSigns()); Object.DestroyImmediate(g0); }
        var w = mk.AddComponent<MonkeyWild>(); w.climb = climb; w.walk = walk; w.leap = AssetDatabase.LoadAllAssetsAtPath(D + "/leap_p2.fbx").OfType<AnimationClip>().First(c => !c.name.StartsWith("__preview")); w.rise = AssetDatabase.LoadAllAssetsAtPath(D + "/monkey_p2_Rise.fbx").OfType<AnimationClip>().First(c => !c.name.StartsWith("__preview")); w.mountClip = AssetDatabase.LoadAllAssetsAtPath(D + "/mount_p2.fbx").OfType<AnimationClip>().First(c => !c.name.StartsWith("__preview")); w.dismountClip = AssetDatabase.LoadAllAssetsAtPath(D + "/dismount_p2.fbx").OfType<AnimationClip>().First(c => !c.name.StartsWith("__preview")); w.branchTurnClip = AssetDatabase.LoadAllAssetsAtPath(D + "/turn_p2.fbx").OfType<AnimationClip>().First(c => !c.name.StartsWith("__preview")); if (System.Environment.GetCommandLineArgs().Contains("-leap")) w.mountStyle = MonkeyWild.MountStyle.Leap; w.tree = tree; w.runInUpdate = false;
        w.restMin = 1.2f; w.restMax = 1.5f; w.idleMin = 1.5f; w.idleMax = 2f; w.seed = 3;
        w.Begin();
        foreach (var hx in mk.GetComponentsInChildren<Transform>(true).Where(x => x.name == "hips")) { string path = hx.name; var pp = hx.parent; while (pp && pp != mk.transform) { path = pp.name + "/" + path; pp = pp.parent; } Log("HIPS " + path + " y-root " + (hx.position.y - mk.transform.position.y).ToString("F2")); }
        Log("PALM walk0 " + mk.GetComponent<MonkeyTrunkGrip>().PalmSigns());
        if (System.Environment.GetCommandLineArgs().Contains("-nohug")) mk.GetComponent<MonkeyTrunkGrip>().hugThick = false;
        float strainWorst = 0f; int strainOver = 0;
        if (System.Environment.GetCommandLineArgs().Contains("-notwist")) w.twistOn = false;
        if (System.Environment.GetCommandLineArgs().Contains("-branchalways")) w.branchChance = 1f;   // every climb goes out on a branch
        if (System.Environment.GetCommandLineArgs().Contains("-nocrown")) foreach (var r in Object.FindObjectsByType<Renderer>(FindObjectsSortMode.None)) if (r.name.StartsWith("Crown")) r.enabled = false;   // test view: see the monkey on a branch through the leaves
        if (System.Environment.GetCommandLineArgs().Contains("-olddismount")) w.dismountClip = null;   // the blended dismount, for comparison
        float twistWorst = 0f;
        if (System.Environment.GetCommandLineArgs().Contains("-raw")) { w.gripOn = false; mk.GetComponent<MonkeyBodyDynamics>().weight = 0f; }
        if (System.Environment.GetCommandLineArgs().Contains("-nolock")) mk.GetComponent<MonkeyTrunkGrip>().lockPaws = false;
        var pawBones = new[] { "arm_left_c", "arm_right_c", "leg_left_c", "leg_right_c" }.Select(nm => mk.GetComponentsInChildren<Transform>().First(x => x.name == nm)).ToArray();
        var pawHist = new Vector3[4, 2]; int pawN = 0, pops = 0, treeFrames = 0; float popMax = 0f; var popBy = new System.Collections.Generic.Dictionary<string, int>(); var popWorst = new System.Collections.Generic.Dictionary<string, float>();
        if (System.Environment.GetCommandLineArgs().Contains("-nodyn")) mk.GetComponent<MonkeyBodyDynamics>().weight = 0f;
        if (System.Environment.GetCommandLineArgs().Contains("-bridge")) { BridgeProbe(w); return; }
        bool climbShot = System.Environment.GetCommandLineArgs().Contains("-climbup");
        if (climbShot)
        {
            w.StartClimbUp(toCam);
            foreach (var r in Object.FindObjectsByType<Renderer>(FindObjectsSortMode.None))   // crown leaves off for this shot only
                if ((r.sharedMaterial && r.sharedMaterial.shader && r.sharedMaterial.shader.name.Contains("LightFx") || r.name.ToLower().Contains("mushroom") || r.name.ToLower().Contains("glow")) && Vector3.Distance(r.bounds.center, tree.GroundBase) < 4f) r.enabled = false;
                else if (r.name.ToLower().Contains("crown") || (r.sharedMaterial && r.sharedMaterial.shader && r.sharedMaterial.shader.name.Contains("Foliage") && r.bounds.center.y > 2f)) r.enabled = false;
        }
        bool bridgeWalk = System.Environment.GetCommandLineArgs().Contains("-bridgewalk");
        if (bridgeWalk)
        {
            var br = Object.FindObjectsByType<MeshRenderer>(FindObjectsSortMode.None).First(r => r.name.ToLower().Contains("bridge"));
            var lb = br.localBounds; Vector3 la = lb.size.x > lb.size.z ? Vector3.right : Vector3.forward;
            Vector3 lax = Vector3.ProjectOnPlane(br.transform.TransformDirection(la), Vector3.up).normalized, cc = br.transform.TransformPoint(lb.center);
            float span = Vector3.Distance(br.transform.TransformPoint(lb.center - Vector3.Scale(la, lb.extents)), br.transform.TransformPoint(lb.center + Vector3.Scale(la, lb.extents))) * 0.5f;
            Log("bridge walk ok " + w.WalkTo(cc + lax * (span + 1.5f), cc - lax * (span + 1.5f)));
            toCam = Vector3.Cross(Vector3.up, lax);
        }

        string root = Directory.GetParent(Application.dataPath).FullName, film = Path.Combine(root, "film_wild");
        if (Directory.Exists(film)) Directory.Delete(film, true); Directory.CreateDirectory(film);
        ShaderUtil.allowAsyncCompilation = false;
        var cgo = new GameObject("WildCam"); var cam = cgo.AddComponent<Camera>(); cam.fieldOfView = 40f; cam.nearClipPlane = 0.05f; cam.farClipPlane = 400f;
        if (cam0) { cam.clearFlags = cam0.clearFlags; cam.backgroundColor = cam0.backgroundColor; cam0.enabled = false;
            var ud = cam0.GetComponent<UnityEngine.Rendering.Universal.UniversalAdditionalCameraData>(); var ud2 = cam.gameObject.AddComponent<UnityEngine.Rendering.Universal.UniversalAdditionalCameraData>();
            if (ud) { ud2.renderPostProcessing = ud.renderPostProcessing; ud2.antialiasing = ud.antialiasing; } }
        int W = 1280, H = 720; var rt = new RenderTexture(W, H, 24) { antiAliasing = 4 }; var img = new Texture2D(W, H, TextureFormat.RGB24, false);
        System.Action<string> shot = nm => { cam.targetTexture = rt; cam.Render(); RenderTexture.active = rt; img.ReadPixels(new Rect(0, 0, W, H), 0, 0); img.Apply(); File.WriteAllBytes(Path.Combine(film, nm + ".jpg"), img.EncodeToJPG(90)); RenderTexture.active = null; cam.targetTexture = null; };

        Vector3 camFocus = mk.transform.position, camPos = Vector3.zero; float tailMin = float.MaxValue; int tailLow = 0; float dt = 1f / FPS; int frames = System.Environment.GetCommandLineArgs().Contains("-short") ? 12 * FPS : System.Environment.GetCommandLineArgs().Contains("-bridgewalk") ? 16 * FPS : System.Environment.GetCommandLineArgs().Contains("-long") ? 70 * FPS : System.Environment.GetCommandLineArgs().Contains("-climbup") ? 12 * FPS : 36 * FPS;
        var hipsT = mk.GetComponentsInChildren<Transform>().First(x => x.name == "hips");
        var headBone = mk.GetComponentsInChildren<Transform>().First(x => x.name == "head"); Quaternion lastHeadQ = headBone.rotation;
        for (int i = -3; i < frames; i++)
        {
            w.Step(i < 0 ? 0f : dt);
            Vector3 body = (w.state == MonkeyWild.State.Dismount || w.state == MonkeyWild.State.Mount || w.state == MonkeyWild.State.BranchLand || w.state == MonkeyWild.State.BranchLeave) ? hipsT.position - Vector3.up * 0.2f : mk.transform.position + Vector3.up * 0.3f;   // the clips keep the root on the ground while the body is up the trunk
            camFocus = i < 0 ? body : Vector3.Lerp(camFocus, body, 0.06f);
            // follow from behind-side of the monkey's heading, eased; pulled in when something is in between
            Vector3 hd = mk.transform.rotation * Vector3.left; hd.y = 0; if (hd.sqrMagnitude < 1e-4f || w.state == MonkeyWild.State.TreeRest || w.state == MonkeyWild.State.ClimbUp || w.state == MonkeyWild.State.ClimbDown) hd = -toCam; hd.Normalize();
            Vector3 want = camFocus - hd * 3.8f + Vector3.Cross(Vector3.up, hd) * 2.2f + Vector3.up * 1.4f;
            camPos = i < 0 ? want : Vector3.Lerp(camPos, want, 0.04f);
            Vector3 cp = camPos;
            if (Physics.Linecast(camFocus, cp, out var hit)) cp = hit.point + (camFocus - cp).normalized * 0.3f;
            cam.transform.position = cp; cam.transform.LookAt(camFocus);
            if (climbShot)
            {   // beside the trunk at the monkey's height, a quarter round from its back, slowly orbiting
                var mp = mk.transform.position; tree.Sample(tree.IndexAtHeight(mp.y), out var ap, out _, out var ar);
                Vector3 nb = Vector3.ProjectOnPlane(mp - ap, Vector3.up).normalized; if (nb.sqrMagnitude < 0.5f) nb = toCam;
                Vector3 want2 = ap + Quaternion.AngleAxis(60f, Vector3.up) * nb * (ar + 3.6f) + Vector3.up * 1.1f;
                foreach (float ang in new[] { 60f, 45f, 75f, 30f, 90f, -60f, -45f, -75f, 105f, -90f })   // first side with a clear view of the monkey
                {
                    Vector3 c2 = ap + Quaternion.AngleAxis(ang, Vector3.up) * nb * (ar + 3.6f) + Vector3.up * 1.1f;
                    if (!Physics.Linecast(c2, mp + Vector3.up * 0.1f + (c2 - mp).normalized * 0.4f)) { want2 = c2; break; }
                }
                camPos = i < 0 ? want2 : Vector3.Lerp(camPos, want2, 0.08f);
                cam.transform.position = camPos; cam.transform.LookAt(mp + Vector3.up * 0.1f); cam.fieldOfView = 45f;
            }
            if (i >= 0 && i < 45) Log("RT f " + i + " " + w.state + " root " + mk.transform.position.ToString("F2") + " hips " + mk.GetComponentsInChildren<Transform>().First(x => x.name == "hips").position.ToString("F2"));
            if (i >= 70 && i <= 80) Log("ROOT f " + i + " " + w.state + " pos " + mk.transform.position.ToString("F3") + " rot " + mk.transform.eulerAngles.ToString("F1") + " hips " + pawBones[0].root.Find("hips")?.position.ToString("F3") + " legR " + pawBones[3].position.ToString("F3"));
            if (i >= 0 && (w.state == MonkeyWild.State.ClimbUp || w.state == MonkeyWild.State.ClimbDown || w.state == MonkeyWild.State.TreeRest)) { float st = mk.GetComponent<MonkeyTrunkGrip>().maxStrain; strainWorst = Mathf.Max(strainWorst, st); if (st > 1f) strainOver++; }
            if (i >= 0) twistWorst = Mathf.Max(twistWorst, mk.GetComponent<MonkeyTwistFix>().ErrorDeg());
            bool onTree = w.state == MonkeyWild.State.ClimbUp || w.state == MonkeyWild.State.ClimbDown || w.state == MonkeyWild.State.TreeRest || w.state == MonkeyWild.State.Mount || w.state == MonkeyWild.State.Dismount; onTree |= w.state == MonkeyWild.State.BranchLand || w.state == MonkeyWild.State.BranchLeave || w.state == MonkeyWild.State.BranchWalk;
            if (i >= 0 && onTree)
            {   // pops: a jump in a paw's motion (second difference of its world position) bigger than 1.5 cm per frame
                for (int k = 0; k < 4; k++) { var pnow = pawBones[k].position; if (pawN >= 2) { float jerk = (pnow - 2 * pawHist[k, 0] + pawHist[k, 1]).magnitude; popMax = Mathf.Max(popMax, jerk); string st = w.state.ToString(); popWorst[st] = Mathf.Max(popWorst.ContainsKey(st) ? popWorst[st] : 0f, jerk); if (jerk > 0.15f) Log("POP f " + i + " " + pawBones[k].name + " " + jerk.ToString("0.000") + " | " + System.Text.RegularExpressions.Regex.Replace(mk.GetComponent<MonkeyTrunkGrip>().debugText, @"rho0 [-0-9.]+ th0 [-0-9]+ ", "")); if (jerk > 0.04f) { pops++; popBy[st] = (popBy.ContainsKey(st) ? popBy[st] : 0) + 1; } } pawHist[k, 1] = pawHist[k, 0]; pawHist[k, 0] = pnow; }
                pawN++; treeFrames++;
            }
            else pawN = 0;
            if (i >= 0 && (w.state == MonkeyWild.State.Walk || w.state == MonkeyWild.State.Idle || w.state == MonkeyWild.State.ToTree)) { float tc = mk.GetComponent<MonkeyBodyDynamics>().TailClearance(); tailMin = Mathf.Min(tailMin, tc); if (tc < 0.03f) { tailLow++; Log("TAILLOW f " + i + " " + tc.ToString("0.000") + " " + w.debugText.Split('|')[0]); } }
            if (i % 15 == 0) Log("f " + i + " " + w.debugText.Split('|')[0]);
            if (cam0 && System.Environment.GetCommandLineArgs().Contains("-scenecam")) { cam.transform.SetPositionAndRotation(cam0.transform.position, cam0.transform.rotation); cam.fieldOfView = cam0.fieldOfView; }   // the level's own camera, fixed
            { var hq = headBone.rotation; if (i > 0) { float hd0 = Quaternion.Angle(lastHeadQ, hq); if (hd0 > 9f) Log("HEADTURN f " + i + " " + w.state + " " + hd0.ToString("F1")); } lastHeadQ = hq; }
            if ((i >= 470 && i <= 490) || (i >= 1524 && i <= 1540)) Log("HANDR f " + i + " " + w.state + " hand " + pawBones[1].position.ToString("F3") + " root " + mk.transform.position.ToString("F3") + " | " + mk.GetComponent<MonkeyTrunkGrip>().debugText);
            shot(i < 0 ? "warmup" : i.ToString("0000"));
        }
        if (cam0) { cam.transform.SetPositionAndRotation(cam0.transform.position, cam0.transform.rotation); cam.fieldOfView = cam0.fieldOfView; shot("scenecam"); }
        Log("PAWPOPS on tree: " + pops + " pops over " + treeFrames + " frames, worst " + popMax.ToString("0.000") + " | " + string.Join(", ", popWorst.Keys.Select(k => k + " " + (popBy.ContainsKey(k) ? popBy[k] : 0) + " worst " + popWorst[k].ToString("0.000"))));
        Log("STRAIN worst reach " + strainWorst.ToString("0.00") + " x arm length, frames past full reach " + strainOver);
        Log("TWIST worst angle between twist bone and wrist " + twistWorst.ToString("0.0") + " deg");
        Log("TAIL min clearance " + tailMin.ToString("0.000") + " m, frames under 3 cm " + tailLow + " / " + frames);
        Log("done " + film + " frames " + frames);
    }
}
