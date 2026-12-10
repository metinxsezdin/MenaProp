using System.Collections.Generic;
using UnityEngine;

// Put this on a tree prefab once. It measures the trunk from the mesh
// (height slices -> centre + radius) so a monkey can climb it in any level.
// The trunk line is stored in local space, so moving/rotating/scaling the tree is fine.
[ExecuteAlways]
public class ClimbableTree : MonoBehaviour
{
    public static readonly List<ClimbableTree> All = new List<ClimbableTree>();

    [Tooltip("Mesh of the trunk. Empty = the biggest mesh whose material name has 'bark' or 'trunk', else the biggest mesh.")]
    public MeshFilter trunkMesh;
    [Tooltip("Slice height in metres.")]
    public float sliceStep = 0.3f;
    [Tooltip("Height above the lowest vertex where the trunk is surely one piece (above the roots).")]
    public float seedHeight = 1.5f;
    [Tooltip("Climbing stops where the trunk gets thinner than this (m).")]
    public float minRadius = 0.08f;
    [Tooltip("Climbing stops where the trunk gets thicker than this (m), e.g. root flare.")]
    public float maxRadius = 2.5f;
    [Tooltip("Ground height under the tree is measured from the bottom slice; extra offset here.")]
    public float bottomOffset = 0.3f;

    // trunk line, local space of this transform
    [HideInInspector] public List<Vector3> localPts = new List<Vector3>();
    [HideInInspector] public List<float> localRadii = new List<float>();
    [HideInInspector] public List<Vector3> localDirs = new List<Vector3>();   // smoothed trunk direction per slice (roots and knots do not tip it)
    [Tooltip("The trunk direction is averaged over this many slices each way, and never leans more than maxLean degrees.")]
    public int dirWindow = 4; public float maxLean = 45f;
    [HideInInspector] public float climbBottom, climbTop; // indices into the line (float)

    void OnEnable() { if (!All.Contains(this)) All.Add(this); if (localPts.Count < 2) Fit(); }
    void OnDisable() { All.Remove(this); }

    MeshFilter PickMesh()
    {
        MeshFilter best = null, bestBark = null; float bs = 0, bb = 0;
        foreach (var mf in GetComponentsInChildren<MeshFilter>())
        {
            if (!mf.sharedMesh) continue;
            var b = mf.GetComponent<Renderer>() ? mf.GetComponent<Renderer>().bounds.size : Vector3.zero;
            float s = b.y;
            var r = mf.GetComponent<Renderer>();
            bool bark = false;
            if (r) foreach (var m in r.sharedMaterials) if (m && (m.name.ToLower().Contains("bark") || m.name.ToLower().Contains("trunk"))) bark = true;
            if (bark && s > bb) { bb = s; bestBark = mf; }
            if (s > bs) { bs = s; best = mf; }
        }
        return bestBark ? bestBark : best;
    }

    [ContextMenu("Fit trunk")]
    public void Fit()
    {
        localPts.Clear(); localRadii.Clear();
        var mf = trunkMesh ? trunkMesh : PickMesh();
        if (!mf || !mf.sharedMesh || !mf.sharedMesh.isReadable) { Debug.LogWarning($"ClimbableTree {name}: trunk mesh missing or not readable"); return; }
        trunkMesh = mf;
        var v = mf.sharedMesh.vertices; var tris = mf.sharedMesh.triangles;
        // vertices plus points along every edge (a low-poly trunk, or a plain cylinder, has points only at its ends)
        var wl = new List<Vector3>(v.Length * 2);
        for (int i = 0; i < v.Length; i++) wl.Add(mf.transform.TransformPoint(v[i]));
        float step = sliceStep * 0.5f;
        for (int t = 0; t < tris.Length; t += 3)
            for (int e = 0; e < 3; e++)
            {
                Vector3 a = wl[tris[t + e]], b = wl[tris[t + (e + 1) % 3]]; int k = Mathf.Min(64, (int)(Vector3.Distance(a, b) / step));
                for (int j = 1; j < k; j++) wl.Add(Vector3.Lerp(a, b, j / (float)k));
            }
        var w = wl.ToArray();
        float y0 = float.MaxValue, y1 = float.MinValue;
        foreach (var q in w) { y0 = Mathf.Min(y0, q.y); y1 = Mathf.Max(y1, q.y); }
        int n = Mathf.Max(2, Mathf.CeilToInt((y1 - y0) / sliceStep));
        var buckets = new List<Vector3>[n];
        for (int i = 0; i < n; i++) buckets[i] = new List<Vector3>();
        foreach (var p in w) buckets[Mathf.Min(n - 1, (int)((p.y - y0) / sliceStep))].Add(p);

        // start above the root flare (seedHeight), then track the trunk up and down from there, keeping only vertices near
        // the previous centre (drops branches and roots). Radius = a low percentile of the distances (bark, not knots).
        int seed = Mathf.Clamp((int)(seedHeight / sliceStep), 0, n - 1);
        while (seed < n - 1 && buckets[seed].Count < 6) seed++;
        var up = Track(buckets, seed, n, +1, y0); var down = Track(buckets, seed - 1, n, -1, y0, up.Count > 0 ? up[0] : (Vector4?)null);
        var all = new List<Vector4>(); for (int i = down.Count - 1; i >= 0; i--) all.Add(down[i]); all.AddRange(up);
        var pts = new List<Vector3>(); var rads = new List<float>();
        foreach (var a in all) { pts.Add(new Vector3(a.x, a.y, a.z)); rads.Add(a.w); }
        // smooth (the bark is knotty; the monkey wants a calm line)
        for (int it = 0; it < 6; it++)
            for (int i = 1; i < pts.Count - 1; i++) { pts[i] = (pts[i - 1] + 2 * pts[i] + pts[i + 1]) / 4; rads[i] = (rads[i - 1] + 2 * rads[i] + rads[i + 1]) / 4; }
        float s = transform.lossyScale.x;
        foreach (var p in pts) localPts.Add(transform.InverseTransformPoint(p));
        foreach (var r in rads) localRadii.Add(r / s);
        localDirs.Clear();
        for (int i = 0; i < pts.Count; i++)
        {
            int a = Mathf.Max(0, i - dirWindow), b = Mathf.Min(pts.Count - 1, i + dirWindow);
            Vector3 d = b > a ? (pts[b] - pts[a]).normalized : Vector3.up;
            if (d.y < 0) d = -d;
            float lean = Vector3.Angle(d, Vector3.up); if (lean > maxLean) d = Vector3.Slerp(Vector3.up, d, maxLean / lean);
            localDirs.Add(transform.InverseTransformDirection(d));
        }
        // climbable range
        climbBottom = 0; climbTop = pts.Count - 1;
        int ib = Mathf.CeilToInt(bottomOffset / sliceStep);
        while (ib < rads.Count && rads[ib] > maxRadius) ib++;
        int it2 = ib; while (it2 < rads.Count - 1 && rads[it2 + 1] >= minRadius) it2++;
        climbBottom = Mathf.Min(ib, pts.Count - 1); climbTop = it2;
    }

    List<Vector4> Track(List<Vector3>[] buckets, int start, int n, int dir, float y0, Vector4? from = null)
    {
        var res = new List<Vector4>(); Vector2 c = Vector2.zero; float rad = 0; bool has = false; int gaps = 0;
        if (from.HasValue) { c = new Vector2(from.Value.x, from.Value.z); rad = from.Value.w; has = true; }
        for (int i = start; i >= 0 && i < n; i += dir)
        {
            var bk = buckets[i];
            Vector2 cc = Vector2.zero; int k = 0;
            foreach (var p in bk) { var q = new Vector2(p.x, p.z); if (!has || (q - c).magnitude < rad * 1.6f + 0.15f) { cc += q; k++; } }
            if (k < 6) { if (++gaps > 3) break; continue; }
            gaps = 0; cc /= k;
            var d = new List<float>();
            foreach (var p in bk) { var q = new Vector2(p.x, p.z); float dd = (q - cc).magnitude; if (!has || dd < rad * 1.6f + 0.15f) d.Add(dd); }
            d.Sort(); float r = d[(int)(d.Count * 0.35f)];
            if (has && dir > 0 && r > rad * 2.2f + 0.1f) break;   // fork / crown: stop
            if (has) { cc = Vector2.Lerp(c, cc, 0.6f); r = Mathf.Lerp(rad, r, 0.6f); }
            c = cc; rad = r; has = true;
            res.Add(new Vector4(cc.x, y0 + (i + 0.5f) * sliceStep, cc.y, r));
        }
        return res;
    }

    public int Count => localPts.Count;
    public float Scale => transform.lossyScale.x;

    // world point/radius/axis at a (fractional) index on the trunk line
    public void Sample(float t, out Vector3 point, out Vector3 axis, out float radius)
    {
        if (Count < 2) { point = transform.position; axis = Vector3.up; radius = 0.3f; return; }
        t = Mathf.Clamp(t, 0, Count - 1.001f);
        int i = (int)t; float f = t - i;
        var a = transform.TransformPoint(localPts[i]); var b = transform.TransformPoint(localPts[i + 1]);
        point = Vector3.Lerp(a, b, f);
        // the axis: the smoothed direction (blended between slices); falls back to the segment if the tree was fitted before
        if (localDirs.Count == Count) axis = transform.TransformDirection(Vector3.Lerp(localDirs[i], localDirs[i + 1], f)).normalized;
        else axis = (b - a).normalized;
        radius = Mathf.Lerp(localRadii[i], localRadii[i + 1], f) * Scale;
    }

    // index whose height is closest to world y
    public float IndexAtHeight(float y)
    {
        for (int i = 0; i < Count - 1; i++)
        {
            float ya = transform.TransformPoint(localPts[i]).y, yb = transform.TransformPoint(localPts[i + 1]).y;
            if (y <= yb) return i + Mathf.Clamp01((y - ya) / Mathf.Max(1e-4f, yb - ya));
        }
        return Count - 1;
    }

    public Vector3 GroundBase { get { Sample(climbBottom, out var p, out _, out _); return p; } }

    public static ClimbableTree Nearest(Vector3 pos, float maxDist)
    {
        ClimbableTree best = null; float bd = maxDist;
        foreach (var t in All) { if (t.Count < 2) continue; var g = t.GroundBase; float d = Vector2.Distance(new Vector2(g.x, g.z), new Vector2(pos.x, pos.z)); if (d < bd) { bd = d; best = t; } }
        return best;
    }

    void OnDrawGizmosSelected()
    {
        for (int i = 0; i < Count; i++)
        {
            Sample(i, out var p, out _, out var r);
            bool ok = i >= climbBottom && i <= climbTop;
            Gizmos.color = ok ? new Color(0.2f, 1, 0.3f) : new Color(1, 0.4f, 0.2f);
            Gizmos.DrawWireSphere(p, r);
            if (i > 0) { Sample(i - 1, out var q, out _, out _); Gizmos.DrawLine(q, p); }
        }
    }
}
