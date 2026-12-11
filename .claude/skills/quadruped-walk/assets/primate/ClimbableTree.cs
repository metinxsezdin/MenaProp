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

    // BRANCHES the monkey can walk out on: centre line + radius per step, local space, all branches in one list
    // (branchStart[i] = first point of branch i). Found from the same mesh: whatever sticks out of the trunk.
    [Tooltip("Branches thinner than this (m) are not walked on.")] public float branchMinRadius = 0.08f;
    [Tooltip("Branches steeper than this (degrees from level) are not walked on.")] public float branchMaxSlope = 45f;
    [Tooltip("Branches shorter than this (m) are not walked on.")] public float branchMinLength = 1.2f;
    [HideInInspector] public List<Vector4> branchPts = new List<Vector4>();
    [HideInInspector] public List<int> branchStart = new List<int>();
    public int BranchCount => branchStart.Count;
    public int BranchLen(int b) => (b + 1 < branchStart.Count ? branchStart[b + 1] : branchPts.Count) - branchStart[b];
    // world centre and radius of branch b at (fractional) point index t along it
    public void BranchSample(int b, float t, out Vector3 point, out float radius)
    {
        int n = BranchLen(b), i0 = Mathf.Clamp(Mathf.FloorToInt(t), 0, n - 1), i1 = Mathf.Min(i0 + 1, n - 1); float u = Mathf.Clamp01(t - i0);
        Vector4 a = branchPts[branchStart[b] + i0], c = branchPts[branchStart[b] + i1], q = Vector4.Lerp(a, c, u);
        point = transform.TransformPoint(new Vector3(q.x, q.y, q.z)); radius = q.w * Scale;
    }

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
        var w = wl.ToArray(); fitPts = w;
        float y0 = float.MaxValue, y1 = float.MinValue;
        foreach (var q in w) { y0 = Mathf.Min(y0, q.y); y1 = Mathf.Max(y1, q.y); }
        int n = Mathf.Max(2, Mathf.CeilToInt((y1 - y0) / sliceStep));
        var buckets = new List<Vector3>[n];
        for (int i = 0; i < n; i++) buckets[i] = new List<Vector3>();
        foreach (var p in w) buckets[Mathf.Min(n - 1, (int)((p.y - y0) / sliceStep))].Add(p);

        // start above the root flare (seedHeight), then track the trunk up and down from there, keeping only vertices near
        // the previous centre (drops branches and roots). Radius = a low percentile of the distances (bark, not knots).
        // The seed: where the tree is narrowest between a quarter and just over half of its height - one clean trunk there, above
        // the roots' spread and below the first forks. (A fixed 1.5 m above the lowest vertex sat in the roots of a tree whose
        // root tips hang low: the line followed a root, then one side of the bark.) seedHeight is the lowest it may be.
        int seed = Mathf.Clamp((int)(seedHeight / sliceStep), 0, n - 1); float bestExt = float.MaxValue;
        for (int i = Mathf.Max(seed, (int)(n * 0.25f)); i <= Mathf.Min(n - 1, (int)(n * 0.55f)); i++)
        {
            if (buckets[i].Count < 12) continue; float x0 = float.MaxValue, x1 = float.MinValue, z0 = float.MaxValue, z1 = float.MinValue;
            foreach (var q in buckets[i]) { x0 = Mathf.Min(x0, q.x); x1 = Mathf.Max(x1, q.x); z0 = Mathf.Min(z0, q.z); z1 = Mathf.Max(z1, q.z); }
            float ext = (x1 - x0) + (z1 - z0); if (ext < bestExt) { bestExt = ext; seed = i; }
        }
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
        FitBranches();
    }

    Vector3[] fitPts; [System.NonSerialized] public string branchLog = "";
    // what sticks out of the trunk above the roots: bark points further than the trunk's radius + 0.15 m from its line, in
    // 0.2 m cells; cells that touch are one branch. Its way out is the main axis of its points (from the end nearest the
    // trunk); slices along it give a centre and a low-percentile radius. Any direction, rising or not.
    void FitBranches()
    {
        branchLog = "";
        branchPts.Clear(); branchStart.Clear(); if (fitPts == null || localPts.Count < 2) return;
        float s = transform.lossyScale.x; Sample(climbBottom, out var gb, out _, out _); Sample(climbTop, out var tp, out _, out _);
        const float C = 0.2f; var cells = new Dictionary<Vector3Int, List<Vector3>>();
        foreach (var p in fitPts)
        {
            if (p.y < gb.y + 2.0f || p.y > tp.y + 3f) continue;   // above the roots (they joined everything into one piece)
            Sample(IndexAtHeight(Mathf.Min(p.y, tp.y)), out var c, out _, out var r);
            Vector3 d = p - c; d.y = 0f; if (d.magnitude < r + 0.3f && p.y <= tp.y) continue;
            var k = new Vector3Int(Mathf.FloorToInt(p.x / C), Mathf.FloorToInt(p.y / C), Mathf.FloorToInt(p.z / C));
            if (!cells.TryGetValue(k, out var l)) cells[k] = l = new List<Vector3>(); l.Add(p);
        }
        var seen = new HashSet<Vector3Int>();
        foreach (var start in cells.Keys)
        {
            if (seen.Contains(start)) continue;
            var comp = new List<Vector3Int>(); var queue = new Queue<Vector3Int>(); queue.Enqueue(start); seen.Add(start);
            while (queue.Count > 0)
            {
                var c = queue.Dequeue(); comp.Add(c);
                for (int dx = -1; dx <= 1; dx++) for (int dy = -1; dy <= 1; dy++) for (int dz = -1; dz <= 1; dz++)
                { var nb = new Vector3Int(c.x + dx, c.y + dy, c.z + dz); if (cells.ContainsKey(nb) && seen.Add(nb)) queue.Enqueue(nb); }
            }
            branchLog += " comp " + comp.Count;
            if (comp.Count < 12) continue;
            var pts = new List<Vector3>(); foreach (var c in comp) pts.AddRange(cells[c]);
            // main axis (power iteration on the covariance)
            Vector3 mean = Vector3.zero; foreach (var q in pts) mean += q; mean /= pts.Count;
            float xx = 0, xy = 0, xz = 0, yy = 0, yz = 0, zz = 0;
            foreach (var q in pts) { Vector3 d = q - mean; xx += d.x * d.x; xy += d.x * d.y; xz += d.x * d.z; yy += d.y * d.y; yz += d.y * d.z; zz += d.z * d.z; }
            Vector3 ax = new Vector3(1, 0.1f, 0.3f).normalized;
            for (int it = 0; it < 30; it++) ax = new Vector3(xx * ax.x + xy * ax.y + xz * ax.z, xy * ax.x + yy * ax.y + yz * ax.z, xz * ax.x + yz * ax.y + zz * ax.z).normalized;
            // the trunk end first: the end whose points are nearer the trunk line
            float tmin = float.MaxValue, tmax = float.MinValue; foreach (var q in pts) { float t = Vector3.Dot(q - mean, ax); tmin = Mathf.Min(tmin, t); tmax = Mathf.Max(tmax, t); }
            float DistTrunk(Vector3 q) { Sample(IndexAtHeight(Mathf.Min(q.y, tp.y)), out var c, out _, out _); Vector3 d = q - c; d.y = 0f; return d.magnitude; }
            if (DistTrunk(mean + ax * tmin) > DistTrunk(mean + ax * tmax)) { ax = -ax; float t0 = tmin; tmin = -tmax; tmax = -t0; }
            var line = new List<Vector4>();
            for (float t = tmin; t <= tmax; t += C)
            {
                var near = new List<Vector3>(); foreach (var q in pts) { float u = Vector3.Dot(q - mean, ax); if (u >= t && u < t + C) near.Add(q); }
                if (near.Count < 6) continue;
                Vector3 cc = Vector3.zero; foreach (var q in near) cc += q; cc /= near.Count;
                var dd = new List<float>(); foreach (var q in near) { Vector3 v2 = q - cc; dd.Add((v2 - ax * Vector3.Dot(v2, ax)).magnitude); } dd.Sort();
                line.Add(new Vector4(cc.x, cc.y, cc.z, dd[(int)(dd.Count * 0.5f)]));
            }
            branchLog += " line " + line.Count + " from " + ((Vector3)line[0]).ToString("F1") + " to " + ((Vector3)line[line.Count - 1]).ToString("F1");
            if (line.Count < 4) continue;
            for (int it = 0; it < 4; it++) for (int i = 1; i < line.Count - 1; i++) line[i] = (line[i - 1] + 2 * line[i] + line[i + 1]) / 4;
            // the longest walkable run (thick enough, not too steep) that starts near the trunk: the joint to the trunk is
            // often steep (a flare), the monkey climbs that part as trunk
            int bs0 = -1, be0 = -1; float bestLen = 0f;
            for (int i0 = 0; i0 < line.Count - 1; i0++)
            {
                if (DistTrunk(line[i0]) > 1.6f) break;
                float L = 0f; int i = i0 + 1;
                for (; i < line.Count; i++)
                {
                    Vector3 a = line[i - 1], b = line[i]; Vector3 a3 = line[Mathf.Max(0, i - 3)];   // slope over 3 slices: one noisy 0.2 m slice threw whole branches out
                    float slope = Mathf.Asin(Mathf.Clamp(Mathf.Abs(b.y - a3.y) / Mathf.Max(1e-4f, Vector3.Distance(a3, b)), 0f, 1f)) * Mathf.Rad2Deg;
                    if (line[i].w < branchMinRadius || slope > branchMaxSlope) break;
                    L += Vector3.Distance(a, b);
                }
                if (L > bestLen) { bestLen = L; bs0 = i0; be0 = i; }
            }
            branchLog += " walk " + bestLen.ToString("F1") + " run " + bs0 + ".." + be0 + " |";
            if (bs0 < 0 || bestLen < branchMinLength) continue;
            branchStart.Add(branchPts.Count);
            for (int i = bs0; i < be0; i++) { var L = line[i]; var lp = transform.InverseTransformPoint(new Vector3(L.x, L.y, L.z)); branchPts.Add(new Vector4(lp.x, lp.y, lp.z, L.w / s)); }
        }
        fitPts = null;
    }

    // a circle through points seen from above (x, z): least squares on x^2 + z^2 = 2ax + 2bz + c, then once more without the points
    // far off it (a branch or a root leaving the trunk). The mean of the points is NOT the centre once a branch adds points on
    // one side: the centre slid to that side, the percentile radius shrank, the window shrank with it, and the line ended up on
    // one flank of the bark with a 0.2 m radius on a 0.8 m trunk.
    static bool FitCircle(List<Vector2> q, out Vector2 c, out float r)
    {
        c = Vector2.zero; r = 0f; if (q.Count < 6) return false;
        for (int pass = 0; pass < 2; pass++)
        {
            double sx = 0, sz = 0, sxx = 0, szz = 0, sxz = 0, sxr = 0, szr = 0, sr = 0; int n = 0;
            foreach (var p in q)
            {
                if (pass == 1 && Mathf.Abs((p - c).magnitude - r) > 0.35f * r + 0.05f) continue;
                double x = p.x, z = p.y, rr = x * x + z * z; sx += x; sz += z; sxx += x * x; szz += z * z; sxz += x * z; sxr += x * rr; szr += z * rr; sr += rr; n++;
            }
            if (n < 6) return pass == 1;
            // normal equations for [2a, 2b, c]
            double a11 = sxx, a12 = sxz, a13 = sx, a22 = szz, a23 = sz, a33 = n, b1 = sxr, b2 = szr, b3 = sr;
            double det = a11 * (a22 * a33 - a23 * a23) - a12 * (a12 * a33 - a23 * a13) + a13 * (a12 * a23 - a22 * a13);
            if (System.Math.Abs(det) < 1e-9) return pass == 1;
            double A = (b1 * (a22 * a33 - a23 * a23) - a12 * (b2 * a33 - a23 * b3) + a13 * (b2 * a23 - a22 * b3)) / det;
            double Bv = (a11 * (b2 * a33 - a23 * b3) - b1 * (a12 * a33 - a23 * a13) + a13 * (a12 * b3 - b2 * a13)) / det;
            double Cv = (a11 * (a22 * b3 - b2 * a23) - a12 * (a12 * b3 - b2 * a13) + b1 * (a12 * a23 - a22 * a13)) / det;
            double cx = A / 2, cz = Bv / 2, r2 = Cv + cx * cx + cz * cz; if (r2 <= 0) return pass == 1;
            c = new Vector2((float)cx, (float)cz); r = (float)System.Math.Sqrt(r2);
        }
        return true;
    }

    List<Vector4> Track(List<Vector3>[] buckets, int start, int n, int dir, float y0, Vector4? from = null)
    {
        var res = new List<Vector4>(); Vector2 c = Vector2.zero; float rad = 0; bool has = false; int gaps = 0;
        if (from.HasValue) { c = new Vector2(from.Value.x, from.Value.z); rad = from.Value.w; has = true; }
        for (int i = start; i >= 0 && i < n; i += dir)
        {
            var bk = buckets[i]; var near = new List<Vector2>();
            float win = dir > 0 ? rad * 1.4f + 0.2f : rad * 1.8f + 0.25f;
            foreach (var p in bk) { var q = new Vector2(p.x, p.z); if (!has || (q - c).magnitude < win) near.Add(q); }
            if (near.Count < 6 || !FitCircle(near, out var cc, out var r)) { if (++gaps > 3) break; continue; }
            if (has && dir > 0 && r > rad * 1.1f)
            {   // a trunk does not get thicker going up: that is a fork's limbs (or a branch) inside the circle. Fit again on the
                // points close round the last centre only, and never let the radius grow.
                var tight = new List<Vector2>(); foreach (var q in near) if ((q - c).magnitude < rad * 1.15f + 0.08f) tight.Add(q);
                if (tight.Count >= 6 && FitCircle(tight, out var c2, out var r2) && (c2 - c).magnitude < rad * 0.5f + 0.1f) { cc = c2; r = Mathf.Min(r2, rad * 1.02f); }
                else { cc = c; r = rad; }
            }
            if (has && (cc - c).magnitude > rad * 0.8f + 0.2f) { if (++gaps > 3) break; continue; }   // not this trunk any more (a fork's other limb)
            gaps = 0;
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
