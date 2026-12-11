// test only: what the hero trees are made of, and a picture of each from two sides
using System.IO; using System.Linq; using UnityEngine; using UnityEditor; using UnityEditor.SceneManagement;
public static class TreeProbe
{
    public static void Run()
    {
        var scene = EditorSceneManager.NewScene(NewSceneSetup.DefaultGameObjects, NewSceneMode.Single);
        string outDir = Path.Combine(Directory.GetParent(Application.dataPath).FullName, "tree_probe"); Directory.CreateDirectory(outDir);
        foreach (var path in new[] { "Assets/ForestGlade/Prefabs/HeroTree_Left_T11.prefab", "Assets/ForestGlade/Prefabs/HeroTree_Right_T13.prefab" })
        {
            var go = (GameObject)PrefabUtility.InstantiatePrefab(AssetDatabase.LoadAssetAtPath<GameObject>(path));
            foreach (var mf in go.GetComponentsInChildren<MeshFilter>())
            {
                var r = mf.GetComponent<Renderer>(); var b = r ? r.bounds : new Bounds();
                Debug.Log("TREEPROBE " + Path.GetFileNameWithoutExtension(path) + " part " + mf.name + " mesh " + (mf.sharedMesh ? mf.sharedMesh.name + " v" + mf.sharedMesh.vertexCount + " sub" + mf.sharedMesh.subMeshCount : "none") + " mats " + (r ? string.Join(",", r.sharedMaterials.Select(m => m ? m.name : "null")) : "") + " bounds c " + b.center.ToString("F2") + " size " + b.size.ToString("F2"));
            }
            var ct = go.GetComponent<ClimbableTree>(); if (ct) { ct.Fit(); Debug.Log("TREEPROBE log " + ct.branchLog); }
            var red = new Material(Shader.Find("Universal Render Pipeline/Unlit")) { color = Color.red };
            var blue = new Material(Shader.Find("Universal Render Pipeline/Unlit")) { color = Color.blue };
            if (ct) for (int i = 0; i < ct.Count; i++)
            {   // the trunk line: a blue ball on the bark's near side at every slice
                ct.Sample(i, out var tp0, out var tax, out var tr0);
                foreach (var dir in new[] { Vector3.back, Vector3.left }) { var sp = GameObject.CreatePrimitive(PrimitiveType.Sphere); sp.transform.position = tp0 + dir * (tr0 + 0.1f); sp.transform.localScale = Vector3.one * 0.2f; sp.GetComponent<Renderer>().sharedMaterial = blue; }
                if (i % 3 == 0) Debug.Log("TREEPROBE slice " + i + " " + tp0.ToString("F2") + " r " + tr0.ToString("F2") + (i >= ct.climbBottom && i <= ct.climbTop ? "" : " (outside climb range)"));
            }
            if (ct) for (int b = 0; b < ct.BranchCount; b++)
            {
                ct.BranchSample(b, 0, out var p0, out var r0); ct.BranchSample(b, ct.BranchLen(b) - 1, out var p1, out var r1);
                Debug.Log("TREEPROBE branch " + b + " points " + ct.BranchLen(b) + " from " + p0.ToString("F2") + " r " + r0.ToString("F2") + " to " + p1.ToString("F2") + " r " + r1.ToString("F2"));
                for (int i = 0; i < ct.BranchLen(b); i++) { ct.BranchSample(b, i, out var q, out var rr); var sp = GameObject.CreatePrimitive(PrimitiveType.Sphere); sp.transform.position = q + Vector3.up * (rr + 0.05f); sp.transform.localScale = Vector3.one * 0.25f; sp.GetComponent<Renderer>().sharedMaterial = red; }
            }
            if (ct) { ct.Sample(ct.climbTop, out var tp, out _, out var tr); Debug.Log("TREEPROBE trunk top y " + tp.y.ToString("F2") + " r " + tr.ToString("F2") + " base " + ct.GroundBase.ToString("F2")); }
            var all = go.GetComponentsInChildren<Renderer>().Select(x => x.bounds).Aggregate((a, c) => { a.Encapsulate(c); return a; });
            var cam = Camera.main; cam.orthographic = true; cam.orthographicSize = all.extents.y * 1.1f; cam.clearFlags = CameraClearFlags.SolidColor; cam.backgroundColor = Color.white;
            var rt = new RenderTexture(1024, 1024, 24); var img = new Texture2D(1024, 1024, TextureFormat.RGB24, false);
            for (int k = 0; k < 2; k++)
            {
                Vector3 dir = k == 0 ? Vector3.forward : Vector3.right;
                cam.transform.position = all.center - dir * 60f; cam.transform.rotation = Quaternion.LookRotation(dir, Vector3.up); cam.farClipPlane = 200f;
                cam.targetTexture = rt; cam.Render(); RenderTexture.active = rt; img.ReadPixels(new Rect(0, 0, 1024, 1024), 0, 0); img.Apply();
                File.WriteAllBytes(Path.Combine(outDir, Path.GetFileNameWithoutExtension(path) + "_" + k + ".jpg"), img.EncodeToJPG(85)); RenderTexture.active = null; cam.targetTexture = null;
            }
            Object.DestroyImmediate(go); foreach (var o in Object.FindObjectsByType<MeshRenderer>(FindObjectsSortMode.None)) if (o.name == "Sphere") Object.DestroyImmediate(o.gameObject);
        }
    }
}
