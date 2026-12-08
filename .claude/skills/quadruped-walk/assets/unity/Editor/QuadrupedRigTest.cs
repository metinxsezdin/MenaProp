// Batch test of QuadrupedRig on an imported model. Run from a shell:
//   Unity.exe -batchmode -nographics -projectPath <project> -executeMethod QuadrupedRigTest.Run -quit -logFile test.log
// Needs one FBX with an in-place gait cycle under Assets/ (the first FBX found whose name contains "trot" or "walk").
// Writes rig_test.txt in the project folder and the same lines to the log, prefixed RIGTEST.
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using UnityEditor;
using UnityEngine;

public static class QuadrupedRigTest
{
    [MenuItem("MenaProp/Quadruped/Add runtime rig to selection")]
    public static void AddToSelection()
    {
        foreach (var go in Selection.gameObjects) if (!go.GetComponent<QuadrupedRig>()) Undo.AddComponent<QuadrupedRig>(go);
    }

    static readonly StringBuilder log = new StringBuilder();
    static void Say(string s) { log.AppendLine(s); Debug.Log("RIGTEST " + s); }

    public static void Run()
    {
        string path = AssetDatabase.FindAssets("t:Model").Select(AssetDatabase.GUIDToAssetPath)
            .FirstOrDefault(p => p.ToLower().Contains("trot") || p.ToLower().Contains("walk"));
        if (path == null) { Say("no gait FBX under Assets"); Finish(1); return; }
        var imp = (ModelImporter)AssetImporter.GetAtPath(path);
        if (imp.animationType != ModelImporterAnimationType.Generic) { imp.animationType = ModelImporterAnimationType.Generic; imp.SaveAndReimport(); }
        var clip = AssetDatabase.LoadAllAssetsAtPath(path).OfType<AnimationClip>().FirstOrDefault(c => !c.name.StartsWith("__preview__"));
        var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(path);
        if (clip == null || prefab == null) { Say("no clip or model in " + path); Finish(1); return; }
        Say("model " + path + ", clip " + clip.name + " " + clip.length.ToString("0.00") + " s at " + clip.frameRate + " fps");

        var go = Object.Instantiate(prefab); go.transform.position = Vector3.zero;
        var rig = go.AddComponent<QuadrupedRig>(); rig.Bind();
        Say("legs bound: " + rig.legs.Count + " (" + string.Join(", ", rig.legs.Select(l => l.name)) + ")");
        if (rig.legs.Count != 4) { Finish(1); return; }
        Transform hips = Find(go, "hips"), head = Find(go, "head");
        Vector3 fwd = head.position - hips.position; fwd.y = 0; fwd.Normalize();
        float hip = hips.position.y; float dt = 1f / clip.frameRate; int n = Mathf.RoundToInt(clip.length * clip.frameRate);
        Say("hip height " + hip.ToString("0.000") + ", facing " + fwd.ToString("0.00") + ", frames " + n);

        // the gait's own ground speed: how fast its planted paws slide back while the root stands still
        var rest = rig.legs.Select(l => float.MaxValue).ToArray(); var back = new List<float>();
        for (int f = 0; f <= n; f++)                       // each paw's height on the ground: the lowest its ball gets in the cycle
        {
            clip.SampleAnimation(go, f * dt);
            for (int i = 0; i < 4; i++) rest[i] = Mathf.Min(rest[i], rig.legs[i].toe.position.y);
        }
        Vector3[] prev = null;
        for (int f = 0; f <= n; f++)
        {
            clip.SampleAnimation(go, f * dt); var cur = rig.legs.Select(l => l.toe.position).ToArray();
            if (prev != null) for (int i = 0; i < 4; i++)
                if (cur[i].y - rest[i] < 0.015f * hip && prev[i].y - rest[i] < 0.015f * hip) back.Add(-Vector3.Dot(cur[i] - prev[i], fwd));
            prev = cur;
        }
        back.Sort(); float speed = back.Count > 0 ? back[back.Count / 2] : 0f;
        Say("ground speed of the cycle " + (speed * 100).ToString("0.00") + " cm/frame (" + back.Count + " planted steps measured)");

        // 1. foot lock: the body is moved at 70 % of that speed, so without help every planted paw slides 30 %
        float[] worst = new float[2], total = new float[2];
        for (int pass = 0; pass < 2; pass++)
        {
            rig.footLock = pass == 1; rig.lookTarget = null; rig.Bind(); prev = null;
            if (pass == 1) for (int f = 0; f <= n; f++) { go.transform.position = Vector3.zero; clip.SampleAnimation(go, f * dt); rig.Solve(dt); }   // one cycle in place first, so the rig has seen every paw on the ground
            foreach (var l in rig.legs) { l.planted = false; l.pull = Vector3.zero; l.release = 0f; } float sum = 0f, mx = 0f; int cnt = 0; float len0 = 0f, lenErr = 0f, reach = 0f;
            for (int f = 0; f <= n * 2; f++)
            {
                go.transform.position = fwd * (0.7f * speed * f);
                clip.SampleAnimation(go, (f % n) * dt);
                var L0 = rig.legs[0]; len0 = Vector3.Distance(L0.upper.position, L0.lower.position);
                var clipBall = rig.legs.Select(l => l.toe.position).ToArray();
                if (pass == 1) rig.Solve(dt);
                lenErr = Mathf.Max(lenErr, Mathf.Abs(Vector3.Distance(L0.upper.position, L0.lower.position) - len0));
                var cur = rig.legs.Select(l => l.toe.position).ToArray();
                if (prev != null) for (int i = 0; i < 4; i++)
                {
                    bool down = clipBall[i].y - rest[i] < 0.015f * hip;
                    if (!down || prevDown == null || !prevDown[i]) continue;
                    Vector3 d = cur[i] - prev[i]; d.y = 0; sum += d.magnitude; mx = Mathf.Max(mx, d.magnitude); cnt++;
                }
                if (pass == 1) for (int i = 0; i < 4; i++) reach = Mathf.Max(reach, rig.legs[i].pull.magnitude);
                prev = cur; prevDown = clipBall.Select((p, i) => p.y - rest[i] < 0.015f * hip).ToArray();
            }
            worst[pass] = mx; total[pass] = cnt > 0 ? sum / cnt : 0f;
            Say((pass == 0 ? "foot lock OFF" : "foot lock ON ") + ": planted paws slide " + (total[pass] * 100).ToString("0.00") + " cm/frame on average, " + (mx * 100).ToString("0.00") + " worst"
                + (pass == 1 ? " | bone length changed by at most " + (lenErr * 1000).ToString("0.000") + " mm | largest pull " + (reach * 100).ToString("0.0") + " cm" : ""));
            prevDown = null;
        }

        // 2. gaze: a target on the ground ahead; the head should turn to it at no more than lookSpeed and then stay on it
        go.transform.position = Vector3.zero; rig.footLock = true; rig.Bind();
        var target = new GameObject("target").transform; target.position = fwd * (1.6f * hip) + Vector3.up * 0f;
        rig.lookTarget = target; rig.lookWeight = 1f; rig.lookSpeed = 60f; rig.lookMaxAngle = 80f;
        Vector3 gazeLocal = head.InverseTransformDirection(fwd); float maxTurn = 0f; Vector3 last = Vector3.zero; var errs = new List<string>();
        for (int f = 0; f <= n * 3; f++)
        {
            clip.SampleAnimation(go, (f % n) * dt); rig.Solve(dt);
            Vector3 g = head.TransformDirection(gazeLocal); float err = Vector3.Angle(g, (target.position - head.position).normalized);
            if (f > 0) maxTurn = Mathf.Max(maxTurn, Vector3.Angle(g, last)); last = g;
            if (f % 10 == 0) errs.Add(err.ToString("0"));
        }
        Say("gaze: angle off the target every 10 frames (deg): " + string.Join(" ", errs) + " | fastest turn " + maxTurn.ToString("0.0") + " deg/frame (limit " + (rig.lookSpeed * dt).ToString("0.0") + " + the clip's own head motion)");
        Object.DestroyImmediate(go); Object.DestroyImmediate(target.gameObject);
        Finish(0);
    }
    static bool[] prevDown;
    static Transform Find(GameObject go, string n) { return go.GetComponentsInChildren<Transform>(true).FirstOrDefault(t => t.name == n); }
    static void Finish(int code)
    {
        File.WriteAllText(Path.Combine(Directory.GetParent(Application.dataPath).FullName, "rig_test.txt"), log.ToString());
        if (Application.isBatchMode) EditorApplication.Exit(code);
    }
}
