// test only: the stand-and-grab mount in the H3 reference's set-up (plain grey, straight 0.3 m trunk, fixed side view,
// monkey walks in from the left) so the two can be put side by side. Batch: -executeMethod MonkeyRefSideFilm.Film -> film_refside/
using System.IO; using System.Linq;
using UnityEngine; using UnityEditor; using UnityEditor.SceneManagement;
public static class MonkeyRefSideFilm
{
    const string D = "Assets/MonkeyP2";
    static AnimationClip C(string f) => AssetDatabase.LoadAllAssetsAtPath(D + "/" + f).OfType<AnimationClip>().First(c => !c.name.StartsWith("__preview"));
    public static void Film()
    {
        var scene = EditorSceneManager.NewScene(NewSceneSetup.DefaultGameObjects, NewSceneMode.Single);
        var lit = Shader.Find("Universal Render Pipeline/Lit"); var grey = new Material(lit) { color = new Color(0.72f, 0.72f, 0.72f) };
        var ground = GameObject.CreatePrimitive(PrimitiveType.Plane); ground.transform.localScale = Vector3.one * 3f; ground.GetComponent<Renderer>().sharedMaterial = grey;
        var trunk = GameObject.CreatePrimitive(PrimitiveType.Cylinder); trunk.name = "Trunk"; trunk.transform.position = new Vector3(0.6f, 4f, 0f); trunk.transform.localScale = new Vector3(0.6f, 4f, 0.6f);
        trunk.GetComponent<Renderer>().sharedMaterial = grey; Object.DestroyImmediate(trunk.GetComponent<Collider>()); trunk.AddComponent<MeshCollider>();
        var ct = trunk.AddComponent<ClimbableTree>(); ct.trunkMesh = trunk.GetComponent<MeshFilter>(); ct.sliceStep = 0.3f; ct.seedHeight = 1.0f; ct.Fit(); Debug.Log("REFSIDE tree slices " + ct.Count + " climb " + ct.climbBottom + ".." + ct.climbTop);
        var mk = (GameObject)PrefabUtility.InstantiatePrefab(AssetDatabase.LoadAssetAtPath<GameObject>(D + "/climb_p2.fbx"));
        var an = mk.GetComponent<Animator>(); if (an) Object.DestroyImmediate(an);
        mk.transform.position = new Vector3(-3.2f, 0f, 0f);
        foreach (var smr in mk.GetComponentsInChildren<SkinnedMeshRenderer>(true)) { smr.forceMatrixRecalculationPerRender = true; smr.updateWhenOffscreen = true; smr.sharedMaterial = grey; }
        var w = mk.AddComponent<MonkeyWild>(); w.climb = C("climb_p2.fbx"); w.walk = C("walk_p2w.fbx"); w.leap = C("leap_p2.fbx"); w.rise = C("monkey_p2_Rise.fbx"); w.mountClip = C("mount_p2.fbx"); w.dismountClip = C("dismount_p2.fbx"); w.branchTurnClip = C("turn_p2.fbx"); w.mountTrack = AssetDatabase.LoadAssetAtPath<TextAsset>(D + "/mount_track.json");
        w.tree = ct; w.runInUpdate = false; w.Begin();
        // face right (+x) and walk to the trunk's left side
        mk.transform.rotation = Quaternion.LookRotation(Vector3.right, Vector3.up) * Quaternion.Inverse(Quaternion.LookRotation(Vector3.left, Vector3.up));
        bool down = System.Environment.GetCommandLineArgs().Contains("-down");   // climb down the left side, step off, walk away
        bool branch = System.Environment.GetCommandLineArgs().Contains("-branch");   // climb the left side, out on a level branch, back, down
        if (branch)
        {   // a level branch out of the trunk's left side at 3.2 m; ClimbableTree measures only the trunk mesh here, so its line is set by hand
            var br = GameObject.CreatePrimitive(PrimitiveType.Cylinder); br.name = "Branch"; br.GetComponent<Renderer>().sharedMaterial = grey;
            br.transform.position = new Vector3(0.6f - 1.5f, 3.2f, 0f); br.transform.rotation = Quaternion.Euler(0, 0, 90); br.transform.localScale = new Vector3(0.36f, 1.5f, 0.36f);
            Object.DestroyImmediate(br.GetComponent<Collider>()); br.AddComponent<CapsuleCollider>().direction = 1;
            ct.branchPts.Clear(); ct.branchStart.Clear(); ct.branchStart.Add(0);
            for (float x = 0.25f; x >= -2.3f; x -= 0.2f) { var lp = ct.transform.InverseTransformPoint(new Vector3(x, 3.2f, 0f)); ct.branchPts.Add(new Vector4(lp.x, lp.y, lp.z, 0.18f / ct.transform.lossyScale.x)); }
            w.branchChance = 1f; w.StartClimbUpFrom(Vector3.left, 1.0f);
        }
        else if (down) w.StartClimbDown(Vector3.left, 2.6f); else w.GoToTree();
        var cam = Camera.main; cam.orthographic = true; cam.orthographicSize = branch ? 3.4f : 2.2f; cam.transform.position = branch ? new Vector3(-1.2f, 3.3f, -10f) : new Vector3(-1.0f, 1.9f, -10f); cam.transform.rotation = Quaternion.identity;
        cam.clearFlags = CameraClearFlags.SolidColor; cam.backgroundColor = new Color(0.78f, 0.78f, 0.78f);
        string film = Path.Combine(Directory.GetParent(Application.dataPath).FullName, "film_refside"); if (Directory.Exists(film)) Directory.Delete(film, true); Directory.CreateDirectory(film);
        ShaderUtil.allowAsyncCompilation = false;
        int W = 1280, H = 704; var rt = new RenderTexture(W, H, 24) { antiAliasing = 4 }; var img = new Texture2D(W, H, TextureFormat.RGB24, false);
        var headT = mk.GetComponentsInChildren<Transform>().First(x => x.name == "head"); Quaternion lastHead = Quaternion.identity; float headWorst = 0f; int headAt = 0;
        var paws = new[] { "arm_left_c", "arm_right_c", "leg_left_c", "leg_right_c", "hips", "head" }.Select(nm => mk.GetComponentsInChildren<Transform>().First(x => x.name == nm)).ToArray(); var ph = new Vector3[2, paws.Length]; int pn = 0;
        for (int i = 0; i < (branch ? 34 : 10) * 30; i++)
        {
            w.Step(1f / 30f);
            if (System.Environment.GetCommandLineArgs().Contains("-close"))
            {   // close, three-quarter from above: the paws on the branch
                var hp = mk.GetComponentsInChildren<Transform>().First(x => x.name == "hips").position;
                Vector3 fw = mk.transform.rotation * Vector3.left; fw.y = 0f; fw.Normalize(); Vector3 sd = Vector3.Cross(Vector3.up, fw);
                if (Vector3.Dot(sd, Vector3.back) < 0f) sd = -sd;   // from the camera's side of the branch
                var hd = mk.GetComponentsInChildren<Transform>().First(x => x.name == "head").position; Vector3 mid = (hp + hd) * 0.5f;   // chest and arms
                cam.orthographic = false; cam.fieldOfView = 38f; cam.transform.position = mid + sd * 2.7f + Vector3.up * 0.45f + fw * 0.2f; cam.transform.LookAt(mid + Vector3.down * 0.3f);
            }
            for (int k = 0; k < paws.Length; k++) { var pnow = paws[k].position; if (pn >= 2) { float j = (pnow - 2 * ph[0, k] + ph[1, k]).magnitude; if (j > 0.03f) Debug.Log("JERK f " + i + " " + w.state + " " + paws[k].name + " " + j.ToString("0.000")); } ph[1, k] = ph[0, k]; ph[0, k] = pnow; } pn++;
            if (i > 0) { float hd0 = Quaternion.Angle(lastHead, headT.rotation); if (hd0 > 9f) Debug.Log("HEADTURN f " + i + " " + w.state + " " + hd0.ToString("F1") + " deg/frame"); }
            if (i > 0) { float hd = Quaternion.Angle(lastHead, headT.rotation); if (hd > headWorst && w.state == MonkeyWild.State.Mount) { headWorst = hd; headAt = i; } } lastHead = headT.rotation;
            { var fl = mk.GetComponentsInChildren<Transform>().First(x => x.name == "leg_left_c"); var fr = mk.GetComponentsInChildren<Transform>().First(x => x.name == "leg_right_c"); var hl = mk.GetComponentsInChildren<Transform>().First(x => x.name == "arm_left_c"); if (i % 6 == 0 || (i > 135 && i < 165)) Debug.Log("REFSIDE f " + w.dbgHand + " | " + i + " " + w.state + " err hips/hand/foot cm " + w.LastTrackErrHips.ToString("F1") + "/" + w.LastTrackErrHand.ToString("F1") + "/" + w.LastTrackErrFoot.ToString("F1") + " root " + mk.transform.position.y.ToString("F2") + " feet " + Mathf.Min(fl.position.y, fr.position.y).ToString("F2") + " hand " + hl.position.y.ToString("F2")); }
            cam.targetTexture = rt; cam.Render(); RenderTexture.active = rt; img.ReadPixels(new Rect(0, 0, W, H), 0, 0); img.Apply();
            File.WriteAllBytes(Path.Combine(film, i.ToString("0000") + ".jpg"), img.EncodeToJPG(90)); RenderTexture.active = null; cam.targetTexture = null;
        }
        Debug.Log("REFSIDE head worst turn in the mount " + headWorst.ToString("F1") + " deg/frame at f" + headAt);
        Debug.Log("REFSIDE done");
    }
}
