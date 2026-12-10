using System.Collections.Generic;
using UnityEngine;

// The P2 rig's forearm twist bones (arm_left_twist / arm_right_twist) hang from the UPPER arm at the elbow and are aimed at
// the wrist by a Damped Track constraint in Blender. Unity has no constraints and the clips do not key these bones, so in
// Unity they stay with the upper arm: half the forearm skin then bends with the upper arm and the forearm looks like jelly.
// This does what the constraint does, after everything else has posed the arm (clips, IK, grip): turn each twist bone, by
// the smallest rotation, so it points at its wrist again. Rest directions come from the skin's bind poses.
[DefaultExecutionOrder(30000)]
public class MonkeyTwistFix : MonoBehaviour
{
    public bool applyInLateUpdate = true;
    class Pair { public Transform twist, wrist; public Vector3 dirLocal; }
    readonly List<Pair> pairs = new List<Pair>();
    bool bound;

    Transform Find(string n) { foreach (var t in GetComponentsInChildren<Transform>(true)) if (t.name == n) return t; return null; }

    public void Bind()
    {
        pairs.Clear(); bound = true;
        // rest pose from any skinned mesh that uses the bones
        foreach (var side in new[] { "left", "right" })
        {
            var tw = Find("arm_" + side + "_twist"); var wr = Find("arm_" + side + "_c");
            if (!tw || !wr) continue;
            Matrix4x4 bpTw = Matrix4x4.identity, bpWr = Matrix4x4.identity; bool ok = false;
            foreach (var smr in GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                int it = System.Array.IndexOf(smr.bones, tw), iw = System.Array.IndexOf(smr.bones, wr);
                if (it < 0 || iw < 0 || smr.sharedMesh == null) continue;
                bpTw = smr.sharedMesh.bindposes[it]; bpWr = smr.sharedMesh.bindposes[iw]; ok = true; break;
            }
            Vector3 dir;
            if (ok)
            {   // bind pose = inverse of the bone's rest matrix (in the mesh's space): rest wrist position seen from the rest twist bone
                Vector3 wristRest = bpWr.inverse.GetColumn(3);
                dir = bpTw.MultiplyPoint3x4(wristRest);
            }
            else dir = tw.InverseTransformPoint(wr.position);   // no skin found: take the current pose as rest
            if (dir.sqrMagnitude < 1e-10f) continue;
            pairs.Add(new Pair { twist = tw, wrist = wr, dirLocal = dir.normalized });
        }
    }

    public void Apply()
    {
        if (!bound) Bind();
        foreach (var p in pairs)
        {
            Vector3 cur = p.twist.TransformDirection(p.dirLocal), want = p.wrist.position - p.twist.position;
            if (want.sqrMagnitude < 1e-10f) continue;
            p.twist.rotation = Quaternion.FromToRotation(cur, want) * p.twist.rotation;
        }
    }

    // degrees between where the twist bones point and their wrists, now (0 = as the constraint wants)
    public float ErrorDeg()
    {
        if (!bound) Bind(); float m = 0f;
        foreach (var p in pairs) m = Mathf.Max(m, Vector3.Angle(p.twist.TransformDirection(p.dirLocal), p.wrist.position - p.twist.position));
        return m;
    }

    void LateUpdate() { if (applyInLateUpdate && Application.isPlaying) Apply(); }
}
