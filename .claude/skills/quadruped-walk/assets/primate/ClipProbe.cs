// test only: sample clips on the P2 prefab at the origin and print where hips / hand sit
using System.Linq; using UnityEngine; using UnityEditor;
public static class ClipProbe
{
    public static void Run()
    {
        const string D = "Assets/MonkeyP2";
        var mk = (GameObject)PrefabUtility.InstantiatePrefab(AssetDatabase.LoadAssetAtPath<GameObject>(D + "/climb_p2.fbx"));
        var an = mk.GetComponent<Animator>(); if (an) Object.DestroyImmediate(an);
        var hips = mk.GetComponentsInChildren<Transform>().First(x => x.name == "hips"); var hand = mk.GetComponentsInChildren<Transform>().First(x => x.name == "arm_left_c");
        foreach (var f in new[] { "mount_p2.fbx", "dismount_p2.fbx" })
        {
            var clips = AssetDatabase.LoadAllAssetsAtPath(D + "/" + f).OfType<AnimationClip>().Where(c => !c.name.StartsWith("__preview")).ToArray();
            foreach (var c in clips)
            {
                Debug.Log("PROBE " + f + " clip " + c.name + " len " + c.length + " curves " + AnimationUtility.GetCurveBindings(c).Length + " first " + string.Join(",", AnimationUtility.GetCurveBindings(c).Take(3).Select(b => b.path + ":" + b.propertyName)));
                foreach (var t in new[] { 0f, 0.3f, c.length - 0.02f })
                { mk.transform.SetPositionAndRotation(Vector3.zero, Quaternion.identity); c.SampleAnimation(mk, t); Debug.Log("PROBE   t " + t.ToString("F2") + " hips " + hips.position.ToString("F2") + " hand " + hand.position.ToString("F2") + " hipsRot " + hips.rotation.eulerAngles.ToString("F0")); }
            }
        }
    }
}
