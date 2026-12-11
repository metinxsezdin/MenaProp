using System.Collections.Generic;
using UnityEngine;
using UnityEngine.AI;

// Wild P2 monkey (not player controlled). It lives around ClimbableTree's it finds in the level by itself:
// sits up in a tree, climbs down (tail first), wanders, stops, goes back and climbs up again.
// Clips are sampled directly (no Animator) so the same code runs in play mode and in edit-mode films (call Step(dt)).
// Both clips are in place and face the rig's local -X (Blender +X); climb_p2 climbs at 1.29 m/s on a 0.3 m trunk.
public class MonkeyWild : MonoBehaviour
{
    public AnimationClip climb, walk;
    [Tooltip("Optional: the run's leap clip (leap_p2). With it the monkey really jumps onto the trunk (push-off, flight).")] public AnimationClip leap;
    [Tooltip("Optional: quad -> biped rise (monkey_p2_Rise). With it the monkey stands up at the trunk and puts its hands on the bark (the reference).")] public AnimationClip rise;
    public enum MountStyle { Clip, Tracked, StandGrab, Leap } public MountStyle mountStyle = MountStyle.Clip;
    [Tooltip("The mount clip (mount_p2.fbx): matched in Blender to the H3 reference's masks and Track-On points.")] public AnimationClip mountClip;
    [Tooltip("Where the clip's trunk is: its axis this far ahead of the clip's root (m), and the clip's trunk radius.")] public float clipTrunkAhead = 0.49f, clipTrunkRadius = 0.31f;
    [Tooltip("Where the mount clip ends in the climb: the climb clip's time (s) and the climb root's height on the bark above the ground (m) - written by extend_into_climb.py.")] public float clipEndClimbTime = 1.2667f, clipEndClimbHeight = 1.7188f;
    [Tooltip("Seconds to ease from the walk into the mount clip's first pose (it sits and looks up).")] public float mountBlendIn = 0.8f;
    [Tooltip("Walking to the tree, it starts looking up at the trunk this far from it (m), at this height on the trunk (m).")] public float lookUpFrom = 4f, lookUpHeight = 2.2f;
    [Tooltip("The dismount clip (dismount_p2.fbx): climbing down the last metre, stepping off and crouching at the foot of the trunk, matched in Blender to an H3 reference. Same trunk placement as the mount clip.")] public AnimationClip dismountClip;
    [Tooltip("Seconds to ease from the climb-down into the dismount clip, and from its last pose into the walk.")] public float dismountBlendIn = 0.5f, walkBlendIn = 0.6f;
    Transform lookAt; Quaternion[] entryRot; Vector3[] entryPos; Vector3 entryHipsW; Quaternion[] disLocR; Vector3[] disLocP; float dismountHipsY = float.NegativeInfinity, walkBlend = 1f;
    [Tooltip("Tracked mount: joint targets per reference frame (mount_track.json, from the H3 reference's Track-On points).")] public TextAsset mountTrack;
    [Tooltip("Wrist to bark (the tracked wrist sits this far off the bark).")] public float wristToBark = 0.12f;
    public int trackFrom = 44, trackTo = 152; public float handoffTime = 0.6f;
    public float grabTime = 0.45f, feetUpTime = 0.55f, riseFrac = 0.6f, feetLift = 0.3f;   // rise only part way (half up, leaning at the trunk); feet go onto the bark just above the ground
    [Tooltip("Climb pace: the clip and the body's climb speed are scaled together (1 = as authored, 1.29 m/s).")] public float climbPace = 0.7f;
    public float climbSpeed = 1.29f, walkSpeed = 1.3f, turnSpeed = 140f;
    public float wanderMin = 3f, wanderMax = 7f, idleMin = 2f, idleMax = 4f, restMin = 2f, restMax = 4f;
    public float mountTime = 1.0f, treeSearch = 30f;
    public LayerMask groundMask = ~0;
    [Header("Navigation (NavMesh)")]
    [Tooltip("If the level has no NavMesh here, bake one around the tree at start (this radius, metres).")]
    public float bakeRadius = 25f;
    public float agentRadius = 0.2f, agentHeight = 0.55f, maxStep = 0.45f, maxSlope = 45f;   // a monkey hops a 40 cm stone step (the glade bridge stairs)
    [Tooltip("Objects with one of these in their name are not walkable (water...).")]
    public string[] avoidNames = { "Water", "Stream", "River", "Pond" };
    public bool runInUpdate = true;
    [HideInInspector] public bool gripOn = true;   // tests: off = the plain clip on the tree
    public int seed = 1;

    public enum State { TreeRest, ClimbDown, Dismount, Walk, Idle, ToTree, Mount, ClimbUp, BranchMount, BranchWalk, BranchExit, BranchLand, BranchLeave }
    [Header("Branches (ClimbableTree finds them)")]
    [Tooltip("Chance that a climb goes out on a branch instead of up to the rest spot.")] [Range(0, 1)] public float branchChance = 0.7f;
    [Tooltip("Seconds to get from the trunk onto the branch's top (and back).")] public float branchMountTime = 2.0f;
    [Tooltip("Walking speed on a branch (m/s), how close to the tip it goes (m), how long it stays out there (s).")] public float branchSpeed = 0.55f, branchTipStop = 0.95f, branchStayMin = 1.5f, branchStayMax = 3.5f;
    [Tooltip("It climbs past the branch this many degrees round the trunk from it, then steps over onto it (not up through it).")] public float branchSideDeg = 55f;
    [Tooltip("Push down on the hips when it lands on the branch (m/s), and how far the body rolls side to side walking on it (degrees).")] public float branchLandKick = 0.7f, branchRollMax = 11f;
    [Tooltip("How far each paw is brought in towards the branch's ridge (0 = the walk's own stance, 1 = all on the line).")] [Range(0, 1)] public float branchNarrow = 0.6f;
    [Tooltip("How fast it turns round on a branch (degrees / s): slower than on the ground.")] public float branchTurnSpeed = 100f;
    [Tooltip("Turning right round on a branch: it rears a little and swings its front round over its hind feet. Seconds for the half turn, and how far the front lifts (degrees).")] public float branchTurnTime = 1.25f, branchRear = 16f;
    [Tooltip("Turning right round on a branch: the clip matched to the H3 reference (turn_p2.fbx: looks back, hands step in under the body, the body swings round across the branch, the feet step round). The clip ends this far along its start heading (m) from where it began, facing back.")] public AnimationClip branchTurnClip;
    public float branchTurnShift = -0.32f, branchTurnBlendIn = 0.4f;
    [Tooltip("The turn clip is left at this time (s): its last frames stand still. It walks on at once from there (no stop after the turn).")] public float branchTurnEnd = 1.95f;
    bool brSettleHold;
    float brClipT = -1f; Vector3 brClipPos; Quaternion brClipRot; Quaternion[] brClipR0; Vector3[] brClipP0;
    float brTurnT = -1f, brTurnSign, brTurnE; Vector3 brTurnPivot, brTurnRoot0, brTurnFw0;
    [Tooltip("How much the fingers and toes wrap round the branch where a paw is down (0 = flat paws).")] [Range(0, 1)] public float branchWrap = 1f;
    [Tooltip("Getting onto a branch is the DISMOUNT clip with the branch's top as its ground (from this time into the clip, s): it climbs past the branch, comes over it, steps down onto it holding the trunk, lets go and crouches. Leaving it is the MOUNT clip from the branch.")] public float branchLandFrom = 0.4f;
    bool brVisited, brWalkOn; float brLandHipsY; string brDbg = "";
    int brIdx = -1; float brT, brEnd, brDir, brStartT, brPhase, brNarrowW, brLookT, brLookW, brCrouch; bool brStay; Vector3 brLook;
    Transform[] lA, lB, lC; Vector3[] lFrom, lGrip; int[] lKind;   // limbs for the step-over: 0,1 arms, 2,3 legs; each bone: 0 body, 1 arm, 2 leg
    static void TwoBoneIK(Transform a, Transform b, Transform c, Vector3 T)
    {
        Vector3 A = a.position, B = b.position, C = c.position;
        float la = (B - A).magnitude, lb = (C - B).magnitude; Vector3 AT = T - A; float d = Mathf.Clamp(AT.magnitude, Mathf.Abs(la - lb) + 1e-3f, (la + lb) * 0.999f);
        Vector3 dir = AT.normalized; Vector3 pole = Vector3.ProjectOnPlane(B - A, dir); if (pole.sqrMagnitude < 1e-8f) pole = Vector3.ProjectOnPlane(Vector3.up, dir);
        pole.Normalize();
        float cosA = (la * la + d * d - lb * lb) / (2 * la * d); float sinA = Mathf.Sqrt(Mathf.Max(0, 1 - cosA * cosA));
        Vector3 Bt = A + dir * (cosA * la) + pole * (sinA * la);
        a.rotation = Quaternion.FromToRotation(B - A, Bt - A) * a.rotation;
        Vector3 C2 = c.position, B2 = b.position; Vector3 Tt = A + dir * d;
        b.rotation = Quaternion.FromToRotation(C2 - B2, Tt - B2) * b.rotation;
    }
    // two-bone IK with the joint held to a side (pole) and never fully straight: an elbow points back and a little out, a knee
    // forward and a little out. Plain TwoBoneIK kept whatever bend the pose had: a nearly straight arm locked or bent forwards.
    static void IKPole(Transform a, Transform b, Transform c, Vector3 T, Vector3 poleDir, float maxExt = 0.95f)
    {
        Vector3 A = a.position, B = b.position;
        float la = (B - A).magnitude, lb = (c.position - B).magnitude; Vector3 AT = T - A; float d = Mathf.Clamp(AT.magnitude, Mathf.Abs(la - lb) + 1e-3f, (la + lb) * maxExt);
        Vector3 dir = AT.sqrMagnitude > 1e-10f ? AT.normalized : Vector3.down; Vector3 pole = Vector3.ProjectOnPlane(poleDir, dir);
        if (pole.sqrMagnitude < 1e-6f) pole = Vector3.ProjectOnPlane(B - A, dir); if (pole.sqrMagnitude < 1e-8f) pole = Vector3.ProjectOnPlane(Vector3.up, dir);
        pole.Normalize();
        float cosA = (la * la + d * d - lb * lb) / (2 * la * d); float sinA = Mathf.Sqrt(Mathf.Max(0, 1 - cosA * cosA));
        Vector3 Bt = A + dir * (cosA * la) + pole * (sinA * la);
        a.rotation = Quaternion.FromToRotation(B - A, Bt - A) * a.rotation;
        Vector3 C2 = c.position, B2 = b.position; Vector3 Tt = A + dir * d;
        b.rotation = Quaternion.FromToRotation(C2 - B2, Tt - B2) * b.rotation;
    }
    Vector3 LimbPole(int k, Vector3 fw)
    {
        Vector3 right = Vector3.Cross(Vector3.up, fw).normalized;
        Vector3 outw = Vector3.Dot(lA[k].position - HipsT.position, right) >= 0f ? right : -right;   // from where the limb IS: by its name ("left" / "right") the joints were pushed inwards and the limbs crossed (the model is mirrored here)
        return k < 2 ? (-fw + outw * 0.35f - Vector3.up * 0.1f) : (fw + outw * 0.3f + Vector3.up * 0.1f);
    }
    void LimbsInit()
    {
        if (lA != null) return;
        lA = new Transform[4]; lB = new Transform[4]; lC = new Transform[4]; lFrom = new Vector3[4]; lGrip = new Vector3[4]; lKind = new int[bones.Length];
        string[] nm = { "arm_left", "arm_right", "leg_left", "leg_right" };
        for (int k = 0; k < 4; k++) foreach (var b in bones) { if (b.name == nm[k] + "_a") lA[k] = b; if (b.name == nm[k] + "_b") lB[k] = b; if (b.name == nm[k] + "_c") lC[k] = b; }
        for (int i = 0; i < bones.Length; i++) lKind[i] = bones[i].name.StartsWith("arm_") ? 1 : bones[i].name.StartsWith("leg_") ? 2 : 0;
    }
    static float S5(float x) { x = Mathf.Clamp01(x); return x * x * x * (x * (6f * x - 15f) + 10f); } Quaternion[] brRot; Vector3 brHips;
    public State state = State.TreeRest;
    public ClimbableTree tree;
    public string debugText = "";

    static readonly Quaternion ROT0 = Quaternion.Inverse(Quaternion.LookRotation(Vector3.left, Vector3.up));
    MonkeyTrunkGrip grip; QuadrupedRig rig;
    Transform[] bones; Quaternion[] rA; Vector3[] pA;
    readonly List<Vector3> corners = new List<Vector3>(); int corner; NavMeshPath navPath; Vector3 navPos; float stuck; Vector3 lastProgressPos;
    float restFrom, restBlend, mountWalkT, reachT = -1f, leapNow = 0.34f, takeoffT = -1f, peakT = -1f; bool kicked;
    public float leapArc = 0.15f; float reachHipsAlong = 0f, reachFeetAlong = 0f, standHips = -1f, bipedHips = -1f;
    [Header("Getting on the tree")] public float leapHeight = 0.45f, crouchTime = 0.28f, leapTime = 0.5f, catchTime = 0.38f, crouchDepth = 0.07f;
    Quaternion treeRot; bool treeRotInit; float lastDt = 1f / 30f;
    MonkeyTwistFix twistFix; [HideInInspector] public bool twistOn = true;
    bool rigStale; float blocked; MonkeyBodyDynamics dyn; float t, clipT, timer; float treeY; Vector3 n;   // n: horizontal direction from the trunk to the monkey
    Vector3 target; Quaternion fromRot, toRot; Vector3 fromPos, toPos;
    System.Random rnd;

    float R(float a, float b) { return a + (float)rnd.NextDouble() * (b - a); }

    public void Begin()
    {
        rnd = new System.Random(seed);
        grip = GetComponent<MonkeyTrunkGrip>(); if (!grip) grip = gameObject.AddComponent<MonkeyTrunkGrip>();
        grip.applyInLateUpdate = false; grip.authoredRadius = 0.3f;
        var list = new List<Transform>(GetComponentsInChildren<Transform>()); list.Remove(transform); bones = list.ToArray();
        rA = new Quaternion[bones.Length]; pA = new Vector3[bones.Length];
        if (!tree) tree = ClimbableTree.Nearest(transform.position, treeSearch);
        if (!tree) { debugText = "no ClimbableTree near"; enabled = false; return; }
        EnsureNavMesh(); navPath = new NavMeshPath();
        var q0 = transform.rotation; transform.rotation = ROT0;   // upright, for the rest data
        Sample(walk, 0f); grip.Init();   // bind-ish pose for the grip's rest data
        rig = GetComponent<QuadrupedRig>(); if (!rig) rig = gameObject.AddComponent<QuadrupedRig>();
        rig.enabled = false;            // solved here, after our own sampling (no LateUpdate pass of its own)
        rig.groundMask = groundMask; rig.footLock = true; rig.rootFromPaws = false; rig.slopeShare = 0.85f; rig.groundRange = 1.5f; rig.maxPull = 0.4f;
        rig.Bind(); transform.rotation = q0;
        lookAt = new GameObject("MonkeyLookAt").transform; lookAt.hideFlags = HideFlags.HideAndDontSave; rig.lookSpeed = 60f;
        dyn = GetComponent<MonkeyBodyDynamics>(); if (!dyn) dyn = gameObject.AddComponent<MonkeyBodyDynamics>();
        twistFix = GetComponent<MonkeyTwistFix>(); if (!twistFix) twistFix = gameObject.AddComponent<MonkeyTwistFix>(); twistFix.applyInLateUpdate = false;
        n = Vector3.ProjectOnPlane(transform.position - tree.GroundBase, Vector3.up); if (n.sqrMagnitude < 1e-4f) n = Vector3.forward; n.Normalize();
        tree.Sample(tree.climbTop, out var top, out _, out _);
        treeY = Mathf.Lerp(tree.GroundBase.y, top.y, 0.75f);
        Enter(state);
    }

    // send it somewhere on foot (tests, scripted moments). False if there is no complete path.
    public bool WalkTo(Vector3 goal, Vector3? startAt = null)
    {
        if (startAt.HasValue) { transform.position = Ground(startAt.Value); transform.rotation = Quaternion.LookRotation(Vector3.ProjectOnPlane(goal - startAt.Value, Vector3.up).normalized, Vector3.up) * ROT0; Sample(walk, 0f); rig.Bind(); rigStale = false; }
        if (!Plan(goal, 200f)) return false;
        state = State.Walk; timer = 0f; return true;
    }

    // tests / scripted moments: stand at the trunk foot on this side and climb up from there
    public void StartClimbUpFrom(Vector3 side, float rootHeight)   // tests: on side `side` of the trunk, this high, climbing up
    {
        n = Vector3.ProjectOnPlane(side, Vector3.up).normalized; Sample(walk, 0f); rig.Bind();
        treeY = tree.GroundBase.y + rootHeight; clipT = 0f; treeRotInit = false; TreePose(treeY, out var p, out var r); transform.SetPositionAndRotation(p, r);
        Sample(climb, 0f); Enter(State.ClimbUp);
    }
    public void StartClimbDown(Vector3 side, float rootHeight)   // tests: on side `side` of the trunk, this high, climbing down
    {
        n = Vector3.ProjectOnPlane(side, Vector3.up).normalized; Sample(walk, 0f); rig.Bind();
        treeY = GroundAtTrunk() + rootHeight; clipT = 0f; treeRotInit = false; TreePose(treeY, out var p, out var r); transform.SetPositionAndRotation(p, r);
        Sample(climb, 0f); Enter(State.ClimbDown);
    }
    public void StartClimbUp(Vector3 side)
    {
        n = Vector3.ProjectOnPlane(side, Vector3.up).normalized;
        transform.position = TakeOffPoint(); transform.rotation = Quaternion.LookRotation(-n, Vector3.up) * ROT0;
        Sample(walk, 0f); rig.Bind(); rigStale = true; Enter(State.Mount);
    }

    public void GoToTree() { Enter(State.ToTree); }   // tests: walk to the tree and get on it

    void Start() { if (Application.isPlaying) Begin(); }
    void Update() { if (runInUpdate && Application.isPlaying) Step(Time.deltaTime); }

    // on the trunk, a change of state resets or switches on the paw grip and the paws jumped to their new holds (up to 1.1 m in
    // one frame after the mount): ease every bone under the hips from the pose before the change, in the world, over a moment
    [Tooltip("Seconds to ease the pose across a change of state on the trunk (mount -> climb, climb -> rest, rest -> climb down).")] public float treeSwitchBlend = 0.5f;
    Quaternion[] swRot; Vector3 swHips; float swT = 1f;
    void Enter(State s)
    {
        if (t > 0f && (s == State.ClimbUp || s == State.ClimbDown || s == State.TreeRest) && bones != null && HipsT)   // not when it is first put on the tree
        {
            if (swRot == null) swRot = new Quaternion[bones.Length];
            if (swT >= 1f) { for (int i = 0; i < bones.Length; i++) swRot[i] = bones[i].rotation; swHips = HipsT.position; swT = 0f; }   // a second change while the ease still runs keeps the first pose: taking it again took the raw new pose (56 cm)
        }
        state = s; timer = 0f;
        switch (s)
        {
            case State.TreeRest: timer = R(restMin, restMax); restFrom = clipT; restBlend = 0f; break;
            case State.ClimbDown: case State.ClimbUp: grip.ResetHold(); rigStale = true;
                if (s == State.ClimbUp && !brVisited && brIdx < 0)
                {
                    brIdx = PickBranch();
                    if (brIdx >= 0)
                    {   // not enough trunk above the branch for the landing clip (a short or leaning trunk): it will walk from the trunk
                        // onto the branch, so it works its way round to the branch's side from the start of the climb
                        brLandHipsY = BranchLandHipsY(); tree.Sample(tree.climbTop, out var tpk, out _, out _); brWalkOn = brLandHipsY > tpk.y - 1.0f;   // on a leaning trunk the hips are up to 0.9 m below the root
                    }
                }
                if (s == State.ClimbDown && ClipDismount)
                {   // the clip starts when the climbing hips come down to where its first frame has them
                    var p0 = transform.position; var q0 = transform.rotation; ClipRootPlace(n, out var rp, out var rq);
                    transform.SetPositionAndRotation(rp, rq); Sample(dismountClip, 0f); dismountHipsY = HipsT.position.y; transform.SetPositionAndRotation(p0, q0); Sample(climb, clipT);   // put the climb pose back: this frame is still drawn
                }
                break;
            case State.BranchMount: case State.BranchExit:
            {   // the pose now, in the world; the move runs over branchMountTime
                fromPos = transform.position; fromRot = transform.rotation;
                if (brRot == null || brRot.Length != bones.Length) brRot = new Quaternion[bones.Length];
                for (int i = 0; i < bones.Length; i++) brRot[i] = bones[i].rotation; brHips = HipsT.position;
                if (s == State.BranchMount)
                {
                    brT = brStartT = BranchStartT(); BranchTop(brT, out toPos, out var along); toRot = Quaternion.LookRotation(along, Vector3.up) * ROT0;
                    LimbsInit(); for (int k = 0; k < 4; k++) lFrom[k] = lC[k].position;
                    for (int k = 0; k < 2; k++)
                    {   // each hand grabs the branch's top where it is nearest that shoulder, on the shoulder's side of the ridge
                        // (a fixed spot out along the branch stretched the arm out straight)
                        Vector3 sh = lA[k].position; float bt = 0f, bd = float.MaxValue;
                        for (float q = 0f; q <= brStartT; q += 0.25f) { BranchTop(q, out var gq, out _); float d = (gq - sh).sqrMagnitude; if (d < bd) { bd = d; bt = q; } }
                        BranchTop(bt, out var g, out var al); Vector3 lat = Vector3.Cross(Vector3.up, al).normalized;
                        lGrip[k] = g + lat * (Vector3.Dot(sh - g, lat) >= 0f ? 0.08f : -0.08f);
                    }
                    var lp = transform.localPosition; var lq = transform.rotation;   // the rig learns the walk at the goal (paws find the branch), then the climb pose is put back: this frame is drawn
                    transform.SetPositionAndRotation(toPos, toRot); Sample(walk, t); rig.Bind(); transform.SetPositionAndRotation(fromPos, fromRot);
                    for (int i = 0; i < bones.Length; i++) if (bones[i] == HipsT || bones[i].IsChildOf(HipsT)) bones[i].rotation = brRot[i]; HipsT.position = brHips;
                }
                else
                {
                    n = BranchSideN(); treeY = BranchStepY(); clipT = 0f; treeRotInit = false; TreePose(treeY, out toPos, out toRot);
                    LimbsInit(); for (int k = 0; k < 4; k++) lFrom[k] = lC[k].position;
                    rig.lookTarget = null;
                }
                break;
            }
            case State.BranchLand:   // the dismount clip onto the branch: as the ground dismount, blended in the world from the climb
                fromPos = transform.position; fromRot = transform.rotation;
                entryRot = new Quaternion[bones.Length]; entryPos = new Vector3[bones.Length];
                for (int i = 0; i < bones.Length; i++) entryRot[i] = bones[i].rotation;
                entryHipsW = HipsT.position; disLocR = null;
                BranchClipRoot(out clipRootPos, out clipRootRot); break;
            case State.BranchLeave:  // the mount clip from the branch: as the ground mount, eased in from the walk
                fromPos = transform.position; fromRot = transform.rotation;
                entryRot = new Quaternion[bones.Length]; entryPos = new Vector3[bones.Length];
                for (int i = 0; i < bones.Length; i++) { entryRot[i] = bones[i].localRotation; entryPos[i] = bones[i].localPosition; }
                rig.lookTarget = null;
                BranchClipRoot(out clipRootPos, out clipRootRot); break;
            case State.BranchWalk:
                brEnd = Mathf.Max(BranchEndT(), brStartT); brDir = 1f; brStay = false; timer = 0f; brPhase = t; brNarrowW = 0f;
                break;   // the rig was bound on the walk when the step-over started: binding again here reset its paws (20 cm)
            case State.Dismount when ClipDismount:   // the climb's root is up the trunk and turned up it, the clip's is on the ground: blend the bones in the WORLD
                fromPos = transform.position; fromRot = transform.rotation;
                entryRot = new Quaternion[bones.Length]; entryPos = new Vector3[bones.Length];
                for (int i = 0; i < bones.Length; i++) entryRot[i] = bones[i].rotation;
                entryHipsW = HipsT.position; disLocR = null;
                ClipRootPlace(n, out clipRootPos, out clipRootRot); break;
            case State.Dismount:
                fromPos = transform.position; fromRot = transform.rotation;
                toPos = tree.GroundBase + n * (BaseRadius() + 0.45f);
                if (NavMesh.SamplePosition(toPos, out var land, 3f, NavMesh.AllAreas)) toPos = land.position;
                toPos = Ground(toPos); toRot = Quaternion.LookRotation(-n, Vector3.up) * ROT0; break;
            case State.Walk:
            {
                if (rigStale) { var pp = transform.position; var qq = transform.rotation; Sample(walk, t); rig.Bind(); transform.SetPositionAndRotation(pp, qq); rigStale = false; }
                bool found = false;
                for (int tries = 0; tries < 16 && !found; tries++)
                {   // a point away from the tree, reachable on the NavMesh (rocks too high and water are not on it)
                    float a = R(-80f, 80f) * Mathf.Deg2Rad + (tries > 7 ? Mathf.PI : 0f), d = R(wanderMin, wanderMax);
                    Vector3 dir = Mathf.Cos(a) * n + Mathf.Sin(a) * Vector3.Cross(Vector3.up, n);
                    found = Plan(tree.GroundBase + dir * d, wanderMax * 2.5f);
                }
                if (!found) { Enter(State.ToTree); return; }   // boxed in: go home
                break;
            }
            case State.Idle: timer = R(idleMin, idleMax); break;
            case State.ToTree:
                brVisited = false; brIdx = -1;
                n = SideAtHeight(transform.position);
                if (!Plan(ClipMount ? ClipStartPoint() : TakeOffPoint(), 60f))      // where the mount starts on this side; else the nearest reachable side
                    for (int k = 1; k < 8; k++) { n = Quaternion.AngleAxis(45f * k, Vector3.up) * n; if (Plan(ClipMount ? ClipStartPoint() : TakeOffPoint(), 60f)) break; }
                break;
            case State.Mount when ClipMount:
                treeRotInit = false; fromPos = transform.position; fromRot = transform.rotation; n = SideAtHeight(transform.position);
                entryRot = new Quaternion[bones.Length]; entryPos = new Vector3[bones.Length];   // the pose it is in now (head already up at the trunk)
                for (int i = 0; i < bones.Length; i++) { entryRot[i] = bones[i].localRotation; entryPos[i] = bones[i].localPosition; }
                rig.lookTarget = null;
                ClipRootPlace(n, out clipRootPos, out clipRootRot); break;
            case State.Mount when Tracked:
                treeRotInit = false; TrackInit(); fromPos = transform.position; fromRot = transform.rotation; n = SideAtHeight(transform.position); trackN = n;
                { tree.Sample(tree.IndexAtHeight(transform.position.y + 1.0f), out var ap, out var ax, out var rr); var lnd = ap + Vector3.ProjectOnPlane(n, ax).normalized * rr; trackGround = transform.position.y; trackS0 = new Vector3(lnd.x, trackGround, lnd.z); }
                break;
            case State.Mount: treeRotInit = false;
                fromPos = transform.position; fromRot = transform.rotation;
                n = SideAtHeight(transform.position);
                var fp = transform.position; var fq = transform.rotation; float riseH = StandGrab ? GrabRise() : LandRise(); transform.SetPositionAndRotation(fp, fq); treeY = fp.y + riseH; TreePose(treeY, out toPos, out toRot);   // the climb starts where it lands on the trunk
                mountWalkT = t; kicked = false;

                leapNow = Mathf.Clamp(Vector3.Distance(fromPos, toPos) / 2.2f, leapTime, 0.6f); break;   // a longer gap takes a longer leap, not a faster one
        }
    }

    // where to stand to leap onto the trunk on side n: under the landing point (trunk surface at leap height), a step out
    // root rise from the ground so that the HIPS end leapHeight above their standing height (the clip has them below the root on the trunk)
    // the climb clip's time where the hands and feet sit (along the climb) as given relative to the hips
    float ClimbTimeLike(float hand, float foot, out float hipsAlong)
    {
        var p = transform.position; var q = transform.rotation; transform.rotation = ROT0; float best = 0f, bestE = float.MaxValue; hipsAlong = 0f;
        Vector3 F = ROT0 * Vector3.left;
        for (int i = 0; i < 32; i++)
        {
            float tt = climb.length * i / 32f; Sample(climb, tt); transform.rotation = ROT0;
            float h = Vector3.Dot(tHips.position - transform.position, F);
            float ha = (Vector3.Dot(armC[0].position - transform.position, F) + Vector3.Dot(armC[1].position - transform.position, F)) * 0.5f - h;
            float fa = (Vector3.Dot(legC[0].position - transform.position, F) + Vector3.Dot(legC[1].position - transform.position, F)) * 0.5f - h;
            float e = (ha - hand) * (ha - hand) + (fa - foot) * (fa - foot);
            if (e < bestE) { bestE = e; best = tt; hipsAlong = h; }
        }
        transform.SetPositionAndRotation(p, q); return best;
    }

    float TrackStandDist() { TrackInit(); var r = Row(trackFrom); return r.hips[0] + wristToBark; }   // root under the reference's hips where it stops

    float LandRise()
    {
        if (reachT < 0f) reachT = FindReachTime();
        if (standHips < 0f)
        {
            var p = transform.position; var q = transform.rotation; transform.rotation = ROT0; Sample(walk, 0f);
            foreach (var b in bones) if (b.name == "hips") standHips = Vector3.Dot(b.position - transform.position, Vector3.up);
            transform.SetPositionAndRotation(p, q);
        }
        return standHips + leapHeight - reachHipsAlong;
    }

    bool StandGrab => mountStyle == MountStyle.StandGrab && rise;
    bool Tracked => mountStyle == MountStyle.Tracked && mountTrack && rise;
    // a branch to go out on: above where it is now, long enough for the clips' footing, with trunk left above it to climb past; -1 = none
    int PickBranch()
    {
        if (!tree || tree.BranchCount == 0 || !dismountClip || !mountClip || rnd.NextDouble() > branchChance) return -1;
        tree.Sample(tree.climbTop, out var top, out _, out _);
        var ok = new List<int>(); var lens = new List<float>(); float longest = 0f;
        for (int b = 0; b < tree.BranchCount; b++)
        {
            tree.BranchSample(b, 0f, out var p0, out var r0); float len = 0f; Vector3 prev = p0;
            for (int i = 1; i < tree.BranchLen(b); i++) { tree.BranchSample(b, i, out var q, out _); len += Vector3.Distance(prev, q); prev = q; }
            if (p0.y > transform.position.y + 1.2f && len >= 1.6f && p0.y + r0 + 1.5f < top.y) { ok.Add(b); lens.Add(len); longest = Mathf.Max(longest, len); }
        }
        // the long ones: any branch at least 70 % as long as the longest (a short steep stub behind the trunk was picked at random,
        // and it never got lined up over it before the trunk ran out)
        var good = new List<int>(); for (int i = 0; i < ok.Count; i++) if (lens[i] >= 0.7f * longest) good.Add(ok[i]);
        return good.Count == 0 ? -1 : good[rnd.Next(good.Count)];
    }
    // which way branch b leaves the trunk (level)
    Vector3 BranchDirH(int b)
    {
        tree.BranchSample(b, 0f, out var p0, out _); tree.BranchSample(b, Mathf.Min(3f, tree.BranchLen(b) - 1), out var p1, out _);
        Vector3 d = p1 - p0; d.y = 0f; return d.sqrMagnitude > 1e-6f ? d.normalized : n;
    }
    // the clips' root for the branch: their bark on the real bark on the branch's side, their ground on the branch's top near the trunk
    void BranchClipRoot(out Vector3 pos, out Quaternion rot)
    {
        Vector3 d = BranchDirH(brIdx); tree.BranchSample(brIdx, 0f, out var bp, out var br);
        tree.Sample(tree.IndexAtHeight(bp.y + br + 1.0f), out var ap, out var ax, out var rr);
        // the clips lie along the BRANCH's own line (it does not leave the trunk dead radially: placed from the trunk's axis the
        // monkey landed beside the branch's ridge and jumped 64 cm onto it): their bark where that line meets the trunk's radius
        tree.BranchSample(brIdx, Mathf.Min(2f, tree.BranchLen(brIdx) - 1), out var lp, out _);
        Vector3 rel = lp - ap; rel.y = 0f; float along0 = Vector3.Dot(rel, d); Vector3 perp = rel - d * along0; float pm = perp.magnitude;
        float sIn = pm < rr ? Mathf.Sqrt(rr * rr - pm * pm) : 0f;                 // from the line's closest point to the axis, out to the bark
        Vector3 bark = ap + perp + d * sIn; float topY = bp.y + br;
        for (int i = 0; i < tree.BranchLen(brIdx); i++)
        {   // the top where the feet come down, about 0.3 m out from the bark
            tree.BranchSample(brIdx, i, out var c, out var r); Vector3 h = c - ap; h.y = 0f; topY = c.y + r;
            if (h.magnitude >= rr + 0.3f) break;
        }
        bark.y = topY; pos = bark + d * (clipTrunkAhead - clipTrunkRadius); rot = Quaternion.LookRotation(-d, Vector3.up) * ROT0;
    }
    // how high the hips are where the landing starts (the dismount clip at branchLandFrom, on the branch)
    float BranchLandHipsY()
    {
        var p0 = transform.position; var q0 = transform.rotation; BranchClipRoot(out var rp, out var rq);
        transform.SetPositionAndRotation(rp, rq); Sample(dismountClip, branchLandFrom); float y = HipsT.position.y;
        transform.SetPositionAndRotation(p0, q0); Sample(climb, clipT); return y;   // the climb pose back: this frame is drawn
    }
    // from the climb straight into the walk on the branch, facing out along it (no clip: there was no height for it)
    void WalkOntoBranch()
    {
        if (entryRot == null || entryRot.Length != bones.Length) entryRot = new Quaternion[bones.Length];
        for (int i = 0; i < bones.Length; i++) entryRot[i] = bones[i].rotation; entryHipsW = HipsT.position; Vector3 hipsW = HipsT.position;
        // where it comes back to for the mount clip
        BranchClipRoot(out var rp, out var rq); transform.SetPositionAndRotation(rp, rq);
        Sample(mountClip, 0f); Vector3 h0 = HipsT.position; Sample(walk, 0f); Vector3 hw = HipsT.position - transform.position; brStartT = NearestBranchT(h0 - hw);
        // on the branch's line where the hips are now, facing out
        brT = Mathf.Max(NearestBranchT(hipsW), 0.5f); BranchTop(brT, out var bp, out var along);
        transform.SetPositionAndRotation(bp, Quaternion.LookRotation(along, Vector3.up) * ROT0);
        Sample(walk, t); rig.Bind(); walkBlend = 0f; brSettleHold = true; Enter(State.BranchWalk);   // out of the climb pose first, then it walks (walking through the ease jumped the paws 57 cm)
        for (int i = 0; i < bones.Length; i++) if (bones[i] == HipsT || bones[i].IsChildOf(HipsT)) bones[i].rotation = entryRot[i];   // this frame is drawn: the climb pose
        HipsT.position = entryHipsW;
    }
    // the point index along the branch nearest a place (level distance)
    float NearestBranchT(Vector3 p)
    {
        float best = 0f, bd = float.MaxValue;
        for (int i = 0; i < tree.BranchLen(brIdx) - 1; i++)
        {
            tree.BranchSample(brIdx, i, out var a, out _); tree.BranchSample(brIdx, i + 1, out var b, out _);
            Vector3 ab = b - a; ab.y = 0f; Vector3 ap = p - a; ap.y = 0f; float u = ab.sqrMagnitude > 1e-8f ? Mathf.Clamp01(Vector3.Dot(ap, ab) / ab.sqrMagnitude) : 0f;
            float d = (ap - ab * u).sqrMagnitude; if (d < bd) { bd = d; best = i + u; }
        }
        return best;
    }
    // climbing past a branch: round the trunk to its side (never up or down through it). The chosen one, once the feet are above
    // it: back round over it, to come down onto it.
    void SteerRoundBranches(bool up, float dt)
    {
        for (int b = 0; b < tree.BranchCount; b++)
        {
            tree.BranchSample(b, 0f, out var bp, out var br); float topY = bp.y + br, baseY = bp.y - br; Vector3 d = BranchDirH(b);
            if (b == brIdx && up && brWalkOn) { n = Vector3.RotateTowards(n, d, 40f * Mathf.Deg2Rad * dt, 0f); continue; }
            if (b == brIdx && up && treeY - 0.55f > topY) { n = Vector3.RotateTowards(n, d, 80f * Mathf.Deg2Rad * dt, 0f); continue; }
            if (brIdx >= 0 && b != brIdx && up)
            {   // coming over the chosen branch to land on it: a branch that leaves the trunk above its head does not push it off
                // again (on a tree with one 1.7 m above the other on the same side it never got lined up, climbed to the top and gave up)
                tree.BranchSample(brIdx, 0f, out var cp, out var cr); if (treeY - 0.55f > cp.y + cr && baseY > cp.y + cr + 1.0f) continue;
            }
            if (treeY > baseY - 1.3f && treeY < topY + 0.7f && Vector3.Angle(n, d) < branchSideDeg)
            {
                Vector3 sa = Quaternion.AngleAxis(branchSideDeg, Vector3.up) * d, sb = Quaternion.AngleAxis(-branchSideDeg, Vector3.up) * d;
                n = Vector3.RotateTowards(n, Vector3.Dot(sa, n) >= Vector3.Dot(sb, n) ? sa : sb, 60f * Mathf.Deg2Rad * dt, 0f);
            }
        }
    }
    // on top of the branch at point t: where the paws walk, and which way is out along it (level)
    void BranchTop(float bt, out Vector3 pos, out Vector3 along)
    {
        tree.BranchSample(brIdx, bt, out var c, out var r); pos = c + Vector3.up * r;
        tree.BranchSample(brIdx, Mathf.Min(bt + 1f, tree.BranchLen(brIdx) - 1), out var c2, out _); tree.BranchSample(brIdx, Mathf.Max(bt - 1f, 0f), out var c1, out _);
        along = c2 - c1; along.y = 0f; along = along.sqrMagnitude > 1e-6f ? along.normalized : n;
    }
    // the side of the trunk it climbs on to pass the branch: branchSideDeg round from the branch, on the side it is nearer
    Vector3 BranchSideN()
    {
        tree.BranchSample(brIdx, 0f, out var p0, out _); tree.BranchSample(brIdx, Mathf.Min(2f, tree.BranchLen(brIdx) - 1), out var p1, out _);
        Vector3 d = p1 - p0; d.y = 0f; d.Normalize();
        Vector3 a = Quaternion.AngleAxis(branchSideDeg, Vector3.up) * d, b = Quaternion.AngleAxis(-branchSideDeg, Vector3.up) * d;
        return Vector3.Dot(a, n) >= Vector3.Dot(b, n) ? a : b;
    }
    // the climb root's height where it steps over: level with the branch's top
    float BranchStepY() { tree.BranchSample(brIdx, 0f, out var bp, out var r); return bp.y + r - 0.25f; }
    // where it gets on / off: the first point whose top is clear of the trunk by the body's length behind the root
    float BranchStartT()
    {
        for (int i = 0; i < tree.BranchLen(brIdx); i++)
        {
            tree.BranchSample(brIdx, i, out var c, out _); tree.Sample(tree.IndexAtHeight(c.y), out var a, out _, out var r);
            Vector3 d = c - a; d.y = 0f; if (d.magnitude >= r + 0.75f) return i;   // the head is 0.6 m ahead of the root walking back
        }
        return Mathf.Max(1f, tree.BranchLen(brIdx) - 2f);
    }
    // the last point index it walks to: branchTipStop short of the tip
    float BranchEndT()
    {
        int L = tree.BranchLen(brIdx); float back = 0f;
        for (int i = L - 1; i > 1; i--) { tree.BranchSample(brIdx, i, out var a, out _); tree.BranchSample(brIdx, i - 1, out var b, out _); back += Vector3.Distance(a, b); if (back >= branchTipStop) return i - 1; }
        return 1f;
    }
    bool ClipMount => mountStyle == MountStyle.Clip && mountClip;
    bool ClipDismount => dismountClip != null;
    Transform hipsBone; Transform HipsT { get { if (!hipsBone) foreach (var b in bones) if (b.name == "hips") hipsBone = b; return hipsBone; } }   // its own field: TrackInit() skips its setup once tHips is set
    Vector3 clipRootPos; Quaternion clipRootRot;

    // the clip's root on side n of the real trunk: the clip's bark (its trunk's near side) on the real bark, at the ground
    void ClipRootPlace(Vector3 side, out Vector3 pos, out Quaternion rot)
    {
        var g = Ground(tree.GroundBase + side * (BaseRadius() + 0.6f));
        tree.Sample(tree.IndexAtHeight(g.y + 1.0f), out var ap, out var ax, out var rr);
        Vector3 bark = ap + Vector3.ProjectOnPlane(side, ax).normalized * rr; bark.y = g.y;
        pos = bark + side * (clipTrunkAhead - clipTrunkRadius); rot = Quaternion.LookRotation(-side, Vector3.up) * ROT0;
    }

    // where the walk must end: under the clip's first-frame hips, minus how far the walk pose has its hips behind the root
    Vector3 ClipStartPoint()
    {
        ClipRootPlace(n, out var rp, out var rq);
        var p = transform.position; var q = transform.rotation; Transform hp = null; foreach (var b in bones) if (b.name == "hips") hp = b;
        transform.SetPositionAndRotation(rp, rq); Sample(mountClip, 0f); Vector3 h0 = hp.position;
        transform.SetPositionAndRotation(rp, rq); Sample(walk, 0f); Vector3 hw = hp.position - rp;
        transform.SetPositionAndRotation(p, q);
        Vector3 target = h0 - hw; target.y = rp.y;
        if (NavMesh.SamplePosition(target, out var nh, 1.5f, NavMesh.AllAreas)) target = nh.position;
        return Ground(target);
    }

    // ---- tracked mount ----
    [System.Serializable] class TRow { public int f; public float[] hips, spine_c, neck_b, head, arm_left_b, arm_left_c, leg_left_b, leg_left_c, tail_a; }
    [System.Serializable] class TData { public int ref_fps, first; public TRow[] rows; }
    TData td; float[] risePitch; Transform tHips, tChest, tHead; Transform[] armA = new Transform[2], armB = new Transform[2], armC = new Transform[2], legA = new Transform[2], legB = new Transform[2], legC = new Transform[2];
    [HideInInspector] public string dbgHand = "";
    Vector3 handoffFrom; Quaternion handoffFromRot; Quaternion[] handoffW; Vector3 handoffHips; float handoffHands; bool handoffWorld;
    Quaternion[] handoffRot; Vector3[] handoffPos; float handoffT = -1f; Vector3 trackN, trackS0; float trackGround;
    public float LastTrackErrHips, LastTrackErrHand, LastTrackErrFoot;   // tests: cm off the reference this frame

    TRow Row(float f)
    {
        int i = Mathf.Clamp(Mathf.FloorToInt(f) - td.first, 0, td.rows.Length - 2); float u = Mathf.Clamp01(f - td.first - i);
        TRow a = td.rows[i], b = td.rows[i + 1], r = new TRow();
        System.Func<float[], float[], float[]> L = (x, y) => new[] { Mathf.Lerp(x[0], y[0], u), Mathf.Lerp(x[1], y[1], u) };
        r.hips = L(a.hips, b.hips); r.spine_c = L(a.spine_c, b.spine_c); r.head = L(a.head, b.head); r.neck_b = L(a.neck_b, b.neck_b);
        r.arm_left_b = L(a.arm_left_b, b.arm_left_b); r.arm_left_c = L(a.arm_left_c, b.arm_left_c); r.leg_left_b = L(a.leg_left_b, b.leg_left_b); r.leg_left_c = L(a.leg_left_c, b.leg_left_c);
        return r;
    }

    // a table point (x from the bark, y above the ground) in the world on side trackN of the trunk
    Vector3 TP(float[] p, float lateral = 0f)
    {
        return trackS0 + trackN * (p[0] + wristToBark) + Vector3.up * p[1] + Vector3.Cross(Vector3.up, trackN) * lateral;
    }

    void TrackInit()
    {
        if (tHips != null && (td != null || !mountTrack)) return;
        if (mountTrack) td = JsonUtility.FromJson<TData>(mountTrack.text);
        foreach (var b in bones)
        {
            if (b.name == "hips") tHips = b; if (b.name == "spine_c") tChest = b; if (b.name == "head") tHead = b;
            for (int k = 0; k < 2; k++) { string sd = k == 0 ? "left" : "right";
                if (b.name == "arm_" + sd + "_a") armA[k] = b; if (b.name == "arm_" + sd + "_b") armB[k] = b; if (b.name == "arm_" + sd + "_c") armC[k] = b;
                if (b.name == "leg_" + sd + "_a") legA[k] = b; if (b.name == "leg_" + sd + "_b") legB[k] = b; if (b.name == "leg_" + sd + "_c") legC[k] = b; }
        }
        if (!rise) return;
        // the rise clip's body pitch over time (hips -> chest, in the root's frame): to pick the base pose for a wanted lean
        var p = transform.position; var q = transform.rotation; transform.rotation = ROT0; risePitch = new float[33];
        for (int i = 0; i <= 32; i++) { Sample(rise, (rise.length - 0.01f) * i / 32f); Vector3 d = tChest.position - tHips.position; risePitch[i] = Mathf.Atan2(d.y, Vector3.Dot(d, ROT0 * Vector3.left)) * Mathf.Rad2Deg; }
        transform.SetPositionAndRotation(p, q);
    }

    float RiseTimeForPitch(float deg)
    {
        int best = 0; for (int i = 1; i <= 32; i++) if (Mathf.Abs(risePitch[i] - deg) < Mathf.Abs(risePitch[best] - deg)) best = i;
        return (rise.length - 0.01f) * best / 32f;
    }

    static void IK(Transform a, Transform b, Transform c, Vector3 T, Vector3 poleP)
    {
        Vector3 A = a.position, B = b.position, C = c.position;
        float la = (B - A).magnitude, lb = (C - B).magnitude; Vector3 AT = T - A; float d = Mathf.Clamp(AT.magnitude, Mathf.Abs(la - lb) + 1e-3f, (la + lb) * 0.999f);
        Vector3 dir = AT.normalized; Vector3 pole = Vector3.ProjectOnPlane(poleP - A, dir); if (pole.sqrMagnitude < 1e-8f) pole = Vector3.ProjectOnPlane(B - A, dir); pole.Normalize();
        float cosA = (la * la + d * d - lb * lb) / (2 * la * d); float sinA = Mathf.Sqrt(Mathf.Max(0, 1 - cosA * cosA));
        Vector3 Bt = A + dir * (cosA * la) + pole * (sinA * la);
        a.rotation = Quaternion.FromToRotation(B - A, Bt - A) * a.rotation;
        Vector3 C2 = c.position, B2 = b.position; b.rotation = Quaternion.FromToRotation(C2 - B2, A + dir * d - B2) * b.rotation;
    }

    // one frame of the tracked mount at reference frame rf
    void TrackedPose(float rf, float dt)
    {
        var r = Row(rf); var rLag = Row(rf - 2f);                          // the far limbs follow the near ones two reference frames later
        Vector3 H = TP(r.hips), Cc = TP(r.spine_c);
        float pitch = Mathf.Atan2(r.spine_c[1] - r.hips[1], r.hips[0] - r.spine_c[0]) * Mathf.Rad2Deg;   // lean of hips -> chest toward the trunk
        Sample(rise, RiseTimeForPitch(pitch));
        // root: face the trunk, then turn about the sideways axis so hips -> chest points where the reference has it, then put the hips there
        Quaternion face = Quaternion.LookRotation(-trackN, Vector3.up) * ROT0; transform.rotation = face;
        Vector3 cur = tChest.position - tHips.position, want = Cc - H;
        transform.rotation = Quaternion.FromToRotation(cur, want) * transform.rotation;
        transform.position += H - tHips.position;
        // limbs: near (left in the reference) and far (right), each at its own shoulder / hip width
        Vector3 lat = Vector3.Cross(Vector3.up, trackN);
        for (int k = 0; k < 2; k++)
        {
            var rr = k == 0 ? r : rLag;
            float wa = Vector3.Dot(armA[k].position - H, lat), wl = Vector3.Dot(legA[k].position - H, lat);
            IK(armA[k], armB[k], armC[k], TP(rr.arm_left_c, wa), TP(rr.arm_left_b, wa));
            IK(legA[k], legB[k], legC[k], TP(rr.leg_left_c, wl), TP(rr.leg_left_b, wl));
        }
        // head: turn the neck (60 %) and the head (40 %) so the neck -> head line points where the reference's does
        if (tHead && tHead.parent)
        {
            Transform nk = tHead.parent; Vector3 wantH = TP(r.head) - TP(r.neck_b), curH = tHead.position - nk.position;
            var qn = Quaternion.FromToRotation(curH, wantH); nk.rotation = Quaternion.Slerp(Quaternion.identity, qn, 0.6f) * nk.rotation;
            curH = tHead.position - nk.position; var qh = Quaternion.FromToRotation(curH, wantH); tHead.rotation = Quaternion.Slerp(Quaternion.identity, qh, 0.4f) * tHead.rotation;
        }
        LastTrackErrHips = (tHips.position - H).magnitude * 100f; LastTrackErrHand = (armC[0].position - TP(r.arm_left_c, Vector3.Dot(armA[0].position - H, lat))).magnitude * 100f;
        LastTrackErrFoot = (legC[0].position - TP(r.leg_left_c, Vector3.Dot(legA[0].position - H, lat))).magnitude * 100f;
    }


    // root rise for the stand-and-grab: the hips end a little above where the risen (biped) monkey has them
    float GrabRise()
    {
        if (reachT < 0f) reachT = FindReachTime();
        if (bipedHips < 0f)
        {
            var p = transform.position; var q = transform.rotation; transform.rotation = ROT0; Sample(rise, rise.length - 0.01f);
            foreach (var b in bones) if (b.name == "hips") bipedHips = Vector3.Dot(b.position - transform.position, Vector3.up);
            transform.SetPositionAndRotation(p, q);
        }
        return feetLift - reachFeetAlong;   // the lowest foot lands on the bark just above the ground: no jump up
    }

    Vector3 TakeOffPoint()
    {   // the trunk's centre line can wander metres between its foot and leap height: work at the landing height, and
        // re-measure the ground where we would stand until it settles
        float gy = Ground(tree.GroundBase + n * (BaseRadius() + 0.45f)).y; Vector3 p = Vector3.zero;
        for (int it = 0; it < 4; it++)
        {
            tree.Sample(tree.IndexAtHeight(gy + (Tracked ? 1.0f : StandGrab ? GrabRise() : LandRise())), out var ap, out var ax, out var r);
            Vector3 nn = Vector3.ProjectOnPlane(n, ax).normalized; Vector3 land = ap + nn * r;
            Vector3 nh0 = Vector3.ProjectOnPlane(nn, Vector3.up).normalized;
            p = new Vector3(land.x, gy, land.z) + nh0 * (Tracked ? TrackStandDist() : 0.45f);
            if (NavMesh.SamplePosition(p, out var nh, 1.5f, NavMesh.AllAreas)) p = nh.position;
            p = Ground(p); gy = p.y;
        }
        return p;
    }

    // horizontal direction from the trunk's centre AT THIS HEIGHT to the monkey
    Vector3 SideAtHeight(Vector3 pos)
    {
        tree.Sample(tree.IndexAtHeight(pos.y + (Tracked ? 1.0f : StandGrab ? GrabRise() : LandRise())), out var ap, out _, out _);
        var d = Vector3.ProjectOnPlane(pos - ap, Vector3.up); return d.sqrMagnitude > 1e-6f ? d.normalized : n;
    }

    float BaseRadius() { tree.Sample(tree.climbBottom, out _, out _, out var r); return r; }

    // real ground height where the monkey meets the trunk (the measured trunk line goes on below the ground, among the roots)
    float GroundAtTrunk()
    {
        tree.Sample(tree.IndexAtHeight(transform.position.y), out var p, out _, out var r);
        var q = p + n * (r + 0.35f); q.y = Mathf.Max(q.y, tree.GroundBase.y) + 4f;
        float best = float.NaN;   // highest hit that is not the tree itself (its root flare would stop the descent metres up)
        foreach (var h in Physics.RaycastAll(q, Vector3.down, 12f, groundMask, QueryTriggerInteraction.Ignore))
            if (!h.collider.transform.IsChildOf(tree.transform) && !(h.point.y <= best)) best = h.point.y;
        return float.IsNaN(best) ? tree.GroundBase.y : best;
    }

    // dry ground all the way, and no step up higher than maxStep between samples 0.25 m apart
    bool PathClear(Vector3 a, Vector3 b)
    {
        int n = Mathf.Max(2, Mathf.CeilToInt(Vector3.Distance(a, b) / 0.25f)); float y = a.y;
        for (int i = 1; i <= n; i++)
        {
            var p = Vector3.Lerp(a, b, i / (float)n); if (!Walkable(p)) return false;
            float gy = Ground(new Vector3(p.x, y, p.z)).y; if (gy - y > maxStep) return false; y = gy;
        }
        return true;
    }

    bool Plan(Vector3 goal, float maxLen)
    {
        if (!NavMesh.SamplePosition(goal, out var g, 1.2f, NavMesh.AllAreas)) return false;
        if (!NavMesh.SamplePosition(transform.position, out var s0, 1.5f, NavMesh.AllAreas)) return false;
        if (!NavMesh.CalculatePath(s0.position, g.position, NavMesh.AllAreas, navPath) || navPath.status != NavMeshPathStatus.PathComplete) return false;
        float len = 0; var c = navPath.corners; for (int i = 1; i < c.Length; i++) len += Vector3.Distance(c[i - 1], c[i]);
        if (len > maxLen) return false;
        corners.Clear(); corners.AddRange(c); corner = Mathf.Min(1, corners.Count - 1); target = corners[corners.Count - 1];
        navPos = s0.position; stuck = 0f; lastProgressPos = transform.position; return true;
    }

    // a NavMesh for this tree's surroundings if the level has none (runtime bake from colliders; once)
    void EnsureNavMesh()
    {
        if (NavMesh.SamplePosition(tree.GroundBase, out _, 3f, NavMesh.AllAreas)) return;
        var center = tree.GroundBase; var bounds = new Bounds(center, new Vector3(bakeRadius * 2, 20f, bakeRadius * 2));
        var sources = new List<NavMeshBuildSource>(); var markups = new List<NavMeshBuildMarkup>();
        foreach (var c in FindObjectsByType<Collider>(FindObjectsSortMode.None))
            foreach (var a in avoidNames) if (c.name.Contains(a)) markups.Add(new NavMeshBuildMarkup { root = c.transform, overrideArea = true, area = 1 });   // 1 = Not Walkable
        NavMeshBuilder.CollectSources(bounds, groundMask, NavMeshCollectGeometry.PhysicsColliders, 0, markups, sources);
        var st = NavMesh.GetSettingsByID(0); st.agentRadius = agentRadius; st.agentHeight = agentHeight; st.agentClimb = maxStep; st.agentSlope = maxSlope;
        st.overrideVoxelSize = true; st.voxelSize = agentRadius / 3f;
        var data = NavMeshBuilder.BuildNavMeshData(st, sources, bounds, Vector3.zero, Quaternion.identity);
        NavMesh.AddNavMeshData(data);
        debugText = "baked navmesh from " + sources.Count + " sources";
    }

    bool Walkable(Vector3 p)
    {
        if (!Physics.Raycast(p + Vector3.up * 3f, Vector3.down, out var h, 10f, ~0, QueryTriggerInteraction.Ignore)) return true;
        foreach (var a in avoidNames) if (h.collider.name.Contains(a)) return false;
        return true;
    }

    Vector3 Ground(Vector3 p)
    {
        // cast from just above the NavMesh height (or the given height): branches and overhangs above are never "ground"
        if (NavMesh.SamplePosition(p, out var nh, 1.0f, NavMesh.AllAreas))
        {
            float top = nh.position.y + 0.8f;
            if (Physics.Raycast(new Vector3(p.x, top, p.z), Vector3.down, out var h, 3f, groundMask, QueryTriggerInteraction.Ignore)) return h.point;
            return new Vector3(p.x, nh.position.y, p.z);
        }
        // off the NavMesh (e.g. right by a trunk): the highest ground below a point well above, not counting the tree itself
        float best = float.NaN;
        foreach (var h in Physics.RaycastAll(p + Vector3.up * 4f, Vector3.down, 10f, groundMask, QueryTriggerInteraction.Ignore))
            if ((!tree || !h.collider.transform.IsChildOf(tree.transform)) && !(h.point.y <= best)) best = h.point.y;
        return float.IsNaN(best) ? p : new Vector3(p.x, best, p.z);
    }

    // body on the trunk at height y: back away from the trunk, head up
    void TreePose(float y, out Vector3 pos, out Quaternion rot)
    {
        float i = tree.IndexAtHeight(y); tree.Sample(i, out var p, out var ax, out var r);
        if (ax.y < 0) ax = -ax;
        var nn = Vector3.ProjectOnPlane(n, ax).normalized;
        pos = p + nn * r; rot = Quaternion.LookRotation(ax, nn) * ROT0;
        // ease the body's turn on a knotty trunk (a wobble of the axis would swing the whole body, and the paws far out with it)
        if (treeRotInit) { treeRot = Quaternion.Slerp(treeRot, rot, 1f - Mathf.Exp(-lastDt / 0.12f)); rot = treeRot; } else { treeRot = rot; treeRotInit = true; }
        grip.axisPoint = p; grip.axisDir = ax; grip.radius = r;
    }

    void Sample(AnimationClip c, float time) { c.SampleAnimation(gameObject, Mathf.Repeat(time, c.length)); }

    // pose = lerp(climb pose, walk pose, w); root transform is set by the caller
    static float Smooth01(float x) { x = Mathf.Clamp01(x); return x * x * (3f - 2f * x); }

    // in the leap clip: take-off = the last moment the hind paws are down before the flight; peak = all four paws highest
    void FindLeapTimes()
    {
        var p = transform.position; var q = transform.rotation;
        Transform[] paws = new Transform[4]; string[] nm = { "arm_left_finger", "arm_right_finger", "leg_left_d", "leg_right_d" };
        foreach (var b in bones) for (int k = 0; k < 4; k++) if (b.name == nm[k]) paws[k] = b;
        int N = 40; var lowAll = new float[N]; var lowHind = new float[N];
        for (int i = 0; i < N; i++)
        {
            float tt = leap.length * i / (N - 1f); Sample(leap, tt); transform.SetPositionAndRotation(p, q);
            float la = float.MaxValue, lh = float.MaxValue;
            for (int k = 0; k < 4; k++) { if (!paws[k]) continue; float h = Vector3.Dot(paws[k].position - p, q * Vector3.up); la = Mathf.Min(la, h); if (k >= 2) lh = Mathf.Min(lh, h); }
            lowAll[i] = la; lowHind[i] = lh;
        }
        int pk = 0; for (int i = 1; i < N; i++) if (lowAll[i] > lowAll[pk]) pk = i;
        float ground = Mathf.Min(lowHind); int to = 0; for (int i = 0; i < pk; i++) if (lowHind[i] < ground + 0.02f) to = i;
        takeoffT = leap.length * to / (N - 1f); peakT = leap.length * pk / (N - 1f);
        if (peakT <= takeoffT) peakT = Mathf.Min(leap.length, takeoffT + 0.2f);
    }

    // the climb clip's time where the hands are furthest up (along the clip's forward): the pose to catch the bark with
    float FindReachTime()
    {
        var p = transform.position; var q = transform.rotation; float best = 0f, bestH = float.MinValue;
        Transform la = null, ra = null; foreach (var b in bones) { if (b.name == "arm_left_c") la = b; if (b.name == "arm_right_c") ra = b; }
        for (int i = 0; i < 32; i++)
        {
            float tt = climb.length * i / 32f; Sample(climb, tt); transform.SetPositionAndRotation(p, q);
            float h = (la && ra) ? Mathf.Min(Vector3.Dot(la.position - p, q * Vector3.left), Vector3.Dot(ra.position - p, q * Vector3.left)) : 0f;   // both hands up
            if (h > bestH) { bestH = h; best = tt; }
        }
        Sample(climb, best); transform.SetPositionAndRotation(p, q);
        foreach (var b in bones) if (b.name == "hips") reachHipsAlong = Vector3.Dot(b.position - p, q * Vector3.left);   // hips below the root along the climb (negative)
        reachFeetAlong = float.MaxValue; foreach (var b in bones) if (b.name == "leg_left_c" || b.name == "leg_right_c") reachFeetAlong = Mathf.Min(reachFeetAlong, Vector3.Dot(b.position - p, q * Vector3.left));   // lowest foot along the climb
        return best;
    }

    void BlendClips(AnimationClip a, float ta, AnimationClip b, float tb, float w)
    {
        var p = transform.position; var q = transform.rotation;
        Sample(a, ta);
        for (int i = 0; i < bones.Length; i++) { rA[i] = bones[i].localRotation; pA[i] = bones[i].localPosition; }
        Sample(b, tb);
        for (int i = 0; i < bones.Length; i++) { bones[i].localRotation = Quaternion.Slerp(rA[i], bones[i].localRotation, w); bones[i].localPosition = Vector3.Lerp(pA[i], bones[i].localPosition, w); }
        transform.SetPositionAndRotation(p, q);
    }

    void BlendPose(float climbTime, float walkTime, float w)
    {
        var p = transform.position; var q = transform.rotation;
        Sample(climb, climbTime);
        for (int i = 0; i < bones.Length; i++) { rA[i] = bones[i].localRotation; pA[i] = bones[i].localPosition; }
        Sample(walk, walkTime);
        for (int i = 0; i < bones.Length; i++) { bones[i].localRotation = Quaternion.Slerp(rA[i], bones[i].localRotation, w); bones[i].localPosition = Vector3.Lerp(pA[i], bones[i].localPosition, w); }
        transform.SetPositionAndRotation(p, q);
    }

    public void Step(float dt)
    {
        if (!tree || bones == null) return;
        t += dt; grip.dt = dt; if (dt > 0f) lastDt = dt;
        float walkCycle = walk.length;
        switch (state)
        {
            case State.TreeRest:
            {   // hold on, paws planted (climb clip frozen on a frame with all four down)
                TreePose(treeY, out var p, out var r); transform.SetPositionAndRotation(p, r);
                restBlend = Mathf.Min(1f, restBlend + dt / 0.4f);
                if (restBlend < 1f) { float rb = restBlend * restBlend * (3f - 2f * restBlend); BlendClips(climb, restFrom, climb, 0f, rb); } else Sample(climb, 0f);
                clipT = restBlend < 1f ? clipT : 0f;   // the next climb starts from the rest frame
                dyn.Apply(dt); grip.climbSpeed = climbSpeed; grip.weight = gripOn ? 1f : 0f; grip.Apply(); dyn.TailStep(dt);
                timer -= dt; if (timer <= 0f) Enter(State.ClimbDown);
                break;
            }
            case State.ClimbDown:
            case State.ClimbUp:
            {
                bool up = state == State.ClimbUp;
                treeY += (up ? 1f : -1f) * climbSpeed * climbPace * dt; clipT += (up ? 1f : -1f) * climbPace * dt;
                TreePose(treeY, out var p, out var r); transform.SetPositionAndRotation(p, r);
                Sample(climb, clipT); TreePose(treeY, out p, out r); transform.SetPositionAndRotation(p, r);
                if (handoffT >= 0f)
                {   // from the tracked mount's last pose into the climb
                    handoffT += dt; float hb = Smooth01(handoffT / handoffTime);
                    if (handoffWorld)
                    {   // blend in the world: every bone's world turn and the hips' place, from the mount's last frame into the climb
                        var cur = new Quaternion[bones.Length]; for (int i = 0; i < bones.Length; i++) cur[i] = bones[i].rotation;
                        Vector3 hipsNow = tHips.position;
                        if (handoffT < 0.1f) treeY -= ((armC[0].position.y + armC[1].position.y) * 0.5f - handoffHands) * 0.9f;   // the first frames: the climb's hands where the mount left them on the bark (measured); the body pulls up to them
                        for (int i = 0; i < bones.Length; i++) bones[i].rotation = Quaternion.Slerp(handoffW[i], cur[i], hb);
                        tHips.position = Vector3.Lerp(handoffHips, hipsNow, hb);
                        dbgHand = "n " + n.ToString("F2") + " fwd " + (transform.rotation * Vector3.left).ToString("F2") + " up " + transform.up.ToString("F2") + " pos " + transform.position.ToString("F2") + " clipT " + clipT.ToString("F3") + " treeY " + treeY.ToString("F2") + " hb " + hb.ToString("F2") + " hipsSnap " + handoffHips.y.ToString("F2") + " hipsClimb " + hipsNow.y.ToString("F2") + " hipsSet " + tHips.position.y.ToString("F2");
                        dbgHand += " handsAfterBlend " + ((armC[0].position.y + armC[1].position.y) * 0.5f).ToString("F2") + " hipsAfter " + tHips.position.y.ToString("F2");
                        if (hb >= 1f) handoffWorld = false;
                    }
                    else
                    {
                        for (int i = 0; i < bones.Length; i++) { bones[i].localRotation = Quaternion.Slerp(handoffRot[i], bones[i].localRotation, hb); bones[i].localPosition = Vector3.Lerp(handoffPos[i], bones[i].localPosition, hb); }
                        transform.SetPositionAndRotation(Vector3.Lerp(handoffFrom, p, hb), Quaternion.Slerp(handoffFromRot, r, hb));
                    }
                    grip.weight = hb; if (hb >= 1f) handoffT = -1f;
                }
                dyn.Apply(dt);
                grip.climbSpeed = (up ? climbSpeed : -climbSpeed) * climbPace; grip.weight = (gripOn ? (handoffT >= 0f ? Smooth01(handoffT / handoffTime) : 1f) : 0f) * Smooth01(swT); grip.Apply(); dyn.TailStep(dt);   // the grip comes on with the state-change ease
                tree.Sample(tree.climbTop, out var top, out _, out _);
                float topY = Mathf.Lerp(tree.GroundBase.y, top.y, 0.8f);
                if (!up && (ClipDismount ? HipsT.position.y <= dismountHipsY : treeY <= GroundAtTrunk() + 0.3f)) Enter(State.Dismount);
                if (tree.BranchCount > 0) SteerRoundBranches(up, dt);
                if (up && brIdx >= 0)
                {   // past the branch, over it, high enough for the landing clip's first pose: come down onto it
                    bool high = HipsT.position.y >= brLandHipsY; Vector3 bd = BranchDirH(brIdx);
                    if (high && Vector3.Angle(n, bd) < 5f) { n = bd; Enter(State.BranchLand); break; }
                    if (brWalkOn)
                    {   // level with the branch and on its side of the trunk: step across onto it
                        tree.BranchSample(brIdx, 0f, out var wp, out var wr);
                        if (Vector3.Angle(n, bd) < 12f && HipsT.position.y >= wp.y + wr - 0.1f) { WalkOntoBranch(); break; }
                    }
                    if (high) treeY -= climbSpeed * climbPace * dt;      // wait at that height until it is over the branch
                    if (treeY > top.y - 0.25f)
                    {   // out of trunk before it was high enough for the landing clip. On a leaning trunk the branch is nearly its
                        // continuation and the hips are level with it already: it walks from the trunk straight onto the branch.
                        if (Vector3.Angle(n, bd) < 30f && HipsT.position.y < brLandHipsY) { WalkOntoBranch(); break; }
                        brIdx = -1;                                       // else carry on as usual
                    }
                }
                if (up && brIdx < 0 && treeY >= topY) Enter(State.TreeRest);
                break;
            }
            case State.Mount when ClipMount:
            {   // the mount clip as matched to the reference: rig, grip and body dynamics off; the root stays where the clip's trunk lines up
                timer += dt; float len = mountClip.length - 0.01f, tt = Mathf.Min(timer, len);
                float e = Mathf.Clamp01(timer / mountBlendIn); e = e * e * e * (e * (6f * e - 15f) + 10f);   // smootherstep: no sudden sit / head-up
                transform.SetPositionAndRotation(Vector3.Lerp(fromPos, clipRootPos, e), Quaternion.Slerp(fromRot, clipRootRot, e));
                Sample(mountClip, tt);
                if (e < 1f) for (int i = 0; i < bones.Length; i++) { bones[i].localRotation = Quaternion.Slerp(entryRot[i], bones[i].localRotation, e); bones[i].localPosition = Vector3.Lerp(entryPos[i], bones[i].localPosition, e); }
                grip.weight = 0f;
                if (timer >= len)
                {   // the clip ends on a still climb pose (made in Blender): carry on climbing from exactly there
                    clipT = clipEndClimbTime; treeY = clipRootPos.y + clipEndClimbHeight;
                    treeRotInit = false; handoffT = -1f; handoffWorld = false;
                    Enter(State.ClimbUp);
                }
                break;
            }
            case State.Mount when Tracked:
            {   // the reference's own motion: joint targets from its tracked points, frame by frame (24 fps), IK onto them
                timer += dt; float rf = trackFrom + timer * td.ref_fps;
                var p0 = transform.position; var q0 = transform.rotation;
                TrackedPose(Mathf.Min(rf, trackTo), dt);
                if (timer < 0.3f)
                {   // ease in from the walk the first 0.3 s (where we stood vs where the reference's monkey stands)
                    float e = Smooth01(timer / 0.3f); transform.SetPositionAndRotation(Vector3.Lerp(fromPos, transform.position, e), Quaternion.Slerp(fromRot, transform.rotation, e));
                }
                dyn.TailStep(dt);
                if (rf >= trackTo)
                {   // hand over to the climb: keep this pose to blend from, and start the climb where the hips are
                    handoffRot = new Quaternion[bones.Length]; handoffPos = new Vector3[bones.Length];
                    for (int i = 0; i < bones.Length; i++) { handoffRot[i] = bones[i].localRotation; handoffPos[i] = bones[i].localPosition; }
                    if (reachT < 0f) reachT = FindReachTime();
                    { float hand = (armC[0].position.y + armC[1].position.y) * 0.5f - tHips.position.y, foot = (legC[0].position.y + legC[1].position.y) * 0.5f - tHips.position.y;
                      float hipsAlong; clipT = ClimbTimeLike(hand, foot, out hipsAlong); treeY = tHips.position.y - hipsAlong; }
                    handoffT = 0f; handoffFrom = transform.position; handoffFromRot = transform.rotation;
                    Enter(State.ClimbUp);
                }
                break;
            }
            case State.Mount when StandGrab:
            {   // as the reference: stand up on the hind legs at the trunk, put the hands on the bark at shoulder height,
                // then bring the feet up onto the trunk and climb
                timer += dt; if (reachT < 0f) reachT = FindReachTime();
                float tr = (rise.length - 0.01f) * riseFrac, T = tr + grabTime + feetUpTime;   // part of the rise only (and never the very end: Sample() wraps time)
                Vector3 toTrunk = -n;
                if (timer < tr)
                {   // rise (in place, facing the trunk), a small step in
                    float k = timer / tr;
                    transform.SetPositionAndRotation(Ground(fromPos + toTrunk * 0.12f * Smooth01(k)), fromRot);
                    Sample(rise, Mathf.Min(timer, tr)); dyn.Apply(dt); dyn.TailStep(dt);
                }
                else
                {
                    float g = Mathf.Clamp01((timer - tr) / grabTime), f = Mathf.Clamp01((timer - tr - grabTime) / feetUpTime);
                    Vector3 p0 = Ground(fromPos + toTrunk * 0.12f);
                    // the root goes from the ground onto the trunk while the feet come up: during the grab only the hands move
                    float m = Smooth01(0.35f * Smooth01(g) + 0.65f * f);
                    transform.SetPositionAndRotation(Vector3.Lerp(p0, toPos, m), Quaternion.Slerp(fromRot, toRot, m));
                    clipT = reachT + f * 0.2f;
                    BlendClips(rise, tr, climb, clipT, m);
                    dyn.Apply(dt);
                    float hg = Smooth01(g);                                         // hands find the bark over the grab
                    grip.weight = gripOn ? hg : 0f; grip.climbSpeed = climbSpeed; grip.airMap = hg;
                    if (grip.weight > 0.01f) grip.Apply(); grip.airMap = 1f; dyn.TailStep(dt);
                }
                if (timer >= T) Enter(State.ClimbUp);
                break;
            }
            case State.Mount:
            {   // crouch at the foot (paws planted), leap up onto the bark reaching with the arms, catch: hands first, body sags and settles
                timer += dt; if (reachT < 0f) reachT = FindReachTime();
                float T = crouchTime + leapNow + catchTime;
                Vector3 side = Vector3.Cross(Vector3.up, -n);
                if (timer < crouchTime)
                {
                    float c = Smooth01(timer / crouchTime);
                    transform.SetPositionAndRotation(fromPos - Vector3.up * crouchDepth * c, Quaternion.AngleAxis(-10f * c, side) * fromRot);   // hips down, head up at the trunk
                    if (leap) { if (takeoffT < 0f) { FindLeapTimes(); transform.SetPositionAndRotation(fromPos - Vector3.up * crouchDepth * c, Quaternion.AngleAxis(-10f * c, side) * fromRot); }
                        BlendClips(walk, mountWalkT, leap, Mathf.Max(0f, takeoffT - 0.08f), c); }     // gather into the leap's take-off
                    else Sample(walk, mountWalkT);
                    dyn.Apply(dt); dyn.TailStep(dt);   // no ground IK here: the leap starts from this same pose (no snap)
                }
                else
                {
                    float u = Mathf.Clamp01((timer - crouchTime) / leapNow), ue = u * u * u * (u * (6f * u - 15f) + 10f);   // speeds up out of the crouch, slows into the bark (no jump in speed)
                    Vector3 p0 = fromPos - Vector3.up * crouchDepth; Quaternion q0 = Quaternion.AngleAxis(-10f, side) * fromRot;
                    // a real arc: up and over onto the bark; the body turns upright in the second half of the flight
                    float arc = leap ? leapArc : 0.12f;
                    transform.SetPositionAndRotation(Vector3.Lerp(p0, toPos, ue) + Vector3.up * 4f * arc * u * (1f - u), Quaternion.Slerp(q0, toRot, Smooth01((u - 0.25f) / 0.75f)));
                    float settle = Mathf.Clamp01((timer - crouchTime - leapNow) / catchTime);
                    clipT = reachT + settle * 0.25f;
                    if (leap)
                    {   // push off and fly with the leap clip, then reach into the climb pose for the catch
                        float lt = Mathf.Lerp(Mathf.Max(0f, takeoffT - 0.08f), peakT, Smooth01(u / 0.6f));
                        BlendClips(leap, lt, climb, clipT, Smooth01((u - 0.45f) / 0.55f));
                    }
                    else BlendClips(walk, mountWalkT, climb, clipT, Smooth01(u));
                    if (u >= 1f && !kicked) { dyn.Kick(-Vector3.up * 0.9f); kicked = true; }   // the weight lands on the hands: the body sags, the spring brings it back
                    dyn.Apply(dt);
                    float g = Smooth01((timer - crouchTime - 0.3f * leapNow) / (0.7f * leapNow + 0.6f * catchTime));   // hands find the bark over the end of the leap and the catch
                    grip.weight = gripOn ? g : 0f; grip.climbSpeed = climbSpeed; grip.airMap = g;
                    if (grip.weight > 0.01f) grip.Apply(); grip.airMap = 1f; dyn.TailStep(dt);
                }
                if (timer >= T) Enter(State.ClimbUp);
                break;
            }
            case State.Dismount when ClipDismount:
            {   // the dismount clip: rig, grip and dynamics off, its trunk on the real trunk; eased in from the climb-down pose
                timer += dt; float len = dismountClip.length - 0.01f, tt = Mathf.Min(timer, len);
                float e = Mathf.Clamp01(timer / dismountBlendIn); e = e * e * e * (e * (6f * e - 15f) + 10f);
                transform.SetPositionAndRotation(clipRootPos, clipRootRot);
                if (disLocR != null) for (int i = 0; i < bones.Length; i++) { bones[i].localRotation = disLocR[i]; bones[i].localPosition = disLocP[i]; }   // bones the clip has no keys for (LionRig) back to the clip's, not last frame's blend
                Sample(dismountClip, tt);
                if (disLocR == null) { disLocR = new Quaternion[bones.Length]; disLocP = new Vector3[bones.Length]; }
                for (int i = 0; i < bones.Length; i++) { disLocR[i] = bones[i].localRotation; disLocP[i] = bones[i].localPosition; }
                if (e < 1f)
                {   // every bone's world turn and the hips' world place, from the climb-down pose into the clip (parents first)
                    var tw = new Quaternion[bones.Length]; for (int i = 0; i < bones.Length; i++) tw[i] = bones[i].rotation;
                    Vector3 th = HipsT.position;
                    for (int i = 0; i < bones.Length; i++) if (bones[i] == HipsT || bones[i].IsChildOf(HipsT)) bones[i].rotation = Quaternion.Slerp(entryRot[i], tw[i], e);
                    HipsT.position = Vector3.Lerp(entryHipsW, th, e);
                }
                grip.weight = 0f; dyn.TailStep(dt);
                dbgHand = "DIS tt " + tt.ToString("F2") + " e " + e.ToString("F2") + " root " + transform.position.ToString("F2") + " rot " + transform.eulerAngles.ToString("F0") + " hips " + HipsT.position.ToString("F2") + " hipsLocal " + HipsT.localPosition.ToString("F2") + " parent " + HipsT.parent.name;
                if (timer >= len)
                {   // crouched at the foot of the trunk: move the root under the clip's hips (as the walk carries them), keep the pose to ease out of
                    for (int i = 0; i < bones.Length; i++) entryRot[i] = bones[i].rotation;   // the crouch in the WORLD: the walk eases out of it
                    entryHipsW = HipsT.position;
                    Vector3 hipsW = HipsT.position; Sample(walk, t); Vector3 d = hipsW - HipsT.position; d.y = 0f;
                    transform.position = Ground(transform.position + d);
                    walkBlend = 0f; Enter(State.Walk);
                    for (int i = 0; i < bones.Length; i++) if (bones[i] == HipsT || bones[i].IsChildOf(HipsT)) bones[i].rotation = entryRot[i];   // this frame is still drawn: the crouch, not the walk sampled to measure
                    HipsT.position = entryHipsW;
                }
                break;
            }
            case State.Dismount:
            {
                timer += dt; float k = Mathf.Clamp01(timer / mountTime), e = k * k * (3 - 2 * k);
                bool down = state == State.Dismount;
                var pos = Vector3.Lerp(fromPos, toPos, e) + Vector3.up * Mathf.Sin(e * Mathf.PI) * 0.15f;
                transform.SetPositionAndRotation(pos, Quaternion.Slerp(fromRot, toRot, e));
                float w = down ? e : 1f - e; clipT += dt * (down ? -0.5f : 0.5f);
                BlendPose(clipT, t, w); dyn.Apply(dt);
                grip.weight = gripOn ? 1f - w * w * w * (w * (6f * w - 15f) + 10f) : 0f;   // smootherstep: the paws peel off the bark gently
                if (grip.weight > 0.01f) { grip.climbSpeed = down ? -climbSpeed : climbSpeed; float am = down ? Mathf.Clamp01(1f - k / 0.45f) : Mathf.Clamp01((k - 0.55f) / 0.45f); grip.airMap = am * am * (3f - 2f * am); grip.Apply(); grip.airMap = 1f; } dyn.TailStep(dt);   // leaving / reaching the trunk: only holding paws stay on it
                if (k >= 1f) Enter(down ? State.Walk : State.ClimbUp);
                break;
            }
            case State.BranchMount:
            case State.BranchExit:
            {   // over the top: the root swings in an arc from the trunk onto the branch (or back), turning to face along it; the
                // pose goes from where it was (in the world) to the walk on the branch / the climb
                bool on = state == State.BranchMount;
                timer += dt; float u = Mathf.Clamp01(timer / branchMountTime), e = u * u * u * (u * (6f * u - 15f) + 10f);
                if (on)
                {   // as in the reference: the hands reach the branch and hold, the body rises, then turns over onto it, the legs come last
                    float rise = S5(u / 0.55f), over = S5((u - 0.3f) / 0.7f), turn = S5((u - 0.25f) / 0.65f);
                    Vector3 pp = new Vector3(Mathf.Lerp(fromPos.x, toPos.x, over), Mathf.Lerp(fromPos.y, toPos.y, rise), Mathf.Lerp(fromPos.z, toPos.z, over)) + Vector3.up * Mathf.Sin(Mathf.PI * over) * 0.08f;
                    transform.SetPositionAndRotation(pp, Quaternion.Slerp(fromRot, toRot, turn));
                    Sample(walk, t); rig.BeginOverlay(); bool fl0 = rig.footLock; rig.footLock = false; rig.Solve(dt); rig.footLock = fl0;
                    var tw0 = new Quaternion[bones.Length]; for (int i = 0; i < bones.Length; i++) tw0[i] = bones[i].rotation; Vector3 th0 = HipsT.position;
                    var walkPaw = new Vector3[4]; for (int k = 0; k < 4; k++) walkPaw[k] = lC[k].position;
                    float wBody = turn, wArm = S5((u - 0.72f) / 0.28f), wLeg = S5((u - 0.45f) / 0.5f);
                    for (int i = 0; i < bones.Length; i++)
                        if (bones[i] == HipsT || bones[i].IsChildOf(HipsT)) bones[i].rotation = Quaternion.Slerp(brRot[i], tw0[i], lKind[i] == 1 ? wArm : lKind[i] == 2 ? wLeg : wBody);
                    HipsT.position = Vector3.Lerp(brHips, th0, wBody);
                    dyn.Apply(dt);   // the body lags the swing over and settles (hips spring, spine lean, steady head); the hands and feet are placed after
                    for (int k = 0; k < 4; k++)
                    {   // hands: reach (0 - 0.3), hold, then onto their walking place; feet: stay on the bark, then swing up onto the branch
                        Vector3 T;
                        if (k < 2) { float reach = S5(u / 0.3f); T = Vector3.Lerp(Vector3.Lerp(lFrom[k], lGrip[k], reach) + Vector3.up * Mathf.Sin(Mathf.PI * reach) * 0.12f, walkPaw[k], wArm); }
                        else T = Vector3.Lerp(lFrom[k], walkPaw[k], wLeg) + Vector3.up * Mathf.Sin(Mathf.PI * wLeg) * 0.18f;
                        TwoBoneIK(lA[k], lB[k], lC[k], T);
                        if (k < 2 && wArm < 1f)
                        {   // the hands hold the branch while the body comes up
                            tree.BranchSample(brIdx, 0f, out var b0, out var rb); tree.BranchSample(brIdx, Mathf.Min(2f, tree.BranchLen(brIdx) - 1), out var b1, out _);
                            grip.WrapPaw(k, b0, b1 - b0, rb, branchWrap * S5(u / 0.3f) * (1f - wArm));
                        }
                    }
                    grip.weight = 0f; dyn.TailStep(dt);
                    if (u >= 1f) { dyn.Kick(Vector3.down * branchLandKick); Enter(State.BranchWalk); }   // its weight comes onto the branch
                    break;
                }
                {   // back onto the trunk: the hands go to the bark first, the body swings out over the side and turns head-up, the legs last
                    float over = S5(u / 0.7f), drop = S5((u - 0.3f) / 0.7f), turn = S5((u - 0.15f) / 0.65f);
                    Vector3 pp = new Vector3(Mathf.Lerp(fromPos.x, toPos.x, over), Mathf.Lerp(fromPos.y, toPos.y, drop), Mathf.Lerp(fromPos.z, toPos.z, over)) + Vector3.up * Mathf.Sin(Mathf.PI * over) * 0.06f;
                    transform.SetPositionAndRotation(pp, Quaternion.Slerp(fromRot, toRot, turn));
                    clipT = 0f; Sample(climb, 0f);
                    var tw1 = new Quaternion[bones.Length]; for (int i = 0; i < bones.Length; i++) tw1[i] = bones[i].rotation; Vector3 th1 = HipsT.position;
                    var climbPaw = new Vector3[4]; for (int k = 0; k < 4; k++) climbPaw[k] = lC[k].position;
                    float wArm = S5(u / 0.4f), wLeg = S5((u - 0.45f) / 0.5f);
                    for (int i = 0; i < bones.Length; i++)
                        if (bones[i] == HipsT || bones[i].IsChildOf(HipsT)) bones[i].rotation = Quaternion.Slerp(brRot[i], tw1[i], lKind[i] == 1 ? wArm : lKind[i] == 2 ? wLeg : turn);
                    HipsT.position = Vector3.Lerp(brHips, th1, turn);
                    dyn.Apply(dt);
                    for (int k = 0; k < 4; k++)
                    {
                        float w = k < 2 ? wArm : wLeg;
                        TwoBoneIK(lA[k], lB[k], lC[k], Vector3.Lerp(lFrom[k], climbPaw[k], w) + Vector3.up * Mathf.Sin(Mathf.PI * w) * (k < 2 ? 0.1f : 0.15f));
                    }
                    grip.weight = 0f; dyn.TailStep(dt);
                    if (u >= 1f) { brIdx = -1; Enter(State.ClimbDown); }
                    break;
                }
#pragma warning disable CS0162
                Vector3 pos = Vector3.Lerp(fromPos, toPos, e) + Vector3.up * Mathf.Sin(Mathf.PI * e) * 0.15f;
                transform.SetPositionAndRotation(pos, Quaternion.Slerp(fromRot, toRot, e));
                if (on) { Sample(walk, t); rig.BeginOverlay(); bool fl = rig.footLock; rig.footLock = false; rig.Solve(dt); rig.footLock = fl; }   // no paw locks while the root sweeps over (they caught and let go: 31 cm) else { clipT = 0f; Sample(climb, 0f); }   // the walk with its paws put on the branch by the rig
                float pw = Smooth01((u - 0.1f) / 0.8f);
                var tw = new Quaternion[bones.Length]; for (int i = 0; i < bones.Length; i++) tw[i] = bones[i].rotation; Vector3 th = HipsT.position;
                for (int i = 0; i < bones.Length; i++) if (bones[i] == HipsT || bones[i].IsChildOf(HipsT)) bones[i].rotation = Quaternion.Slerp(brRot[i], tw[i], pw);
                HipsT.position = Vector3.Lerp(brHips, th, pw);
                dyn.Apply(dt); grip.weight = 0f; dyn.TailStep(dt);
                if (u >= 1f) { if (on) Enter(State.BranchWalk); else { brIdx = -1; Enter(State.ClimbDown); } }
                break;
            }
            case State.BranchLand:
            {   // the dismount clip with the branch's top as its ground (see State.Dismount when ClipDismount)
                timer += dt; float len = dismountClip.length - 0.01f, tt = Mathf.Min(timer + branchLandFrom, len);
                float e = Mathf.Clamp01(timer / dismountBlendIn); e = e * e * e * (e * (6f * e - 15f) + 10f);
                transform.SetPositionAndRotation(clipRootPos, clipRootRot);
                if (disLocR != null) for (int i = 0; i < bones.Length; i++) { bones[i].localRotation = disLocR[i]; bones[i].localPosition = disLocP[i]; }
                Sample(dismountClip, tt);
                if (disLocR == null) { disLocR = new Quaternion[bones.Length]; disLocP = new Vector3[bones.Length]; }
                for (int i = 0; i < bones.Length; i++) { disLocR[i] = bones[i].localRotation; disLocP[i] = bones[i].localPosition; }
                if (e < 1f)
                {
                    var tw = new Quaternion[bones.Length]; for (int i = 0; i < bones.Length; i++) tw[i] = bones[i].rotation;
                    Vector3 th = HipsT.position;
                    for (int i = 0; i < bones.Length; i++) if (bones[i] == HipsT || bones[i].IsChildOf(HipsT)) bones[i].rotation = Quaternion.Slerp(entryRot[i], tw[i], e);
                    HipsT.position = Vector3.Lerp(entryHipsW, th, e);
                }
                grip.weight = 0f; dyn.TailStep(dt);
                if (timer + branchLandFrom >= len)
                {   // crouched on the branch facing the trunk: the walk takes over (it turns round and goes out), eased from this pose in the world
                    for (int i = 0; i < bones.Length; i++) entryRot[i] = bones[i].rotation;
                    entryHipsW = HipsT.position; Vector3 hipsW = HipsT.position;
                    // where it will come back to for the mount clip: under that clip's first-frame hips
                    Sample(mountClip, 0f); Vector3 h0 = HipsT.position; Sample(walk, 0f); Vector3 hw = HipsT.position - transform.position;
                    brStartT = NearestBranchT(h0 - hw);
                    // the root under the crouch's hips, on the branch's line
                    Sample(walk, t); Vector3 d = hipsW - HipsT.position; d.y = 0f;
                    brT = NearestBranchT(transform.position + d); BranchTop(brT, out var bpos, out _);
                    transform.position = bpos; Sample(walk, t); rig.Bind();
                    walkBlend = 0f; brSettleHold = true; Enter(State.BranchWalk);
                    for (int i = 0; i < bones.Length; i++) if (bones[i] == HipsT || bones[i].IsChildOf(HipsT)) bones[i].rotation = entryRot[i];   // this frame is drawn: the crouch
                    HipsT.position = entryHipsW;
                }
                break;
            }
            case State.BranchLeave:
            {   // the mount clip from the branch (see State.Mount when ClipMount): then it climbs on up to its rest
                timer += dt; float len = mountClip.length - 0.01f, tt = Mathf.Min(timer, len);
                float e = Mathf.Clamp01(timer / mountBlendIn); e = e * e * e * (e * (6f * e - 15f) + 10f);
                transform.SetPositionAndRotation(Vector3.Lerp(fromPos, clipRootPos, e), Quaternion.Slerp(fromRot, clipRootRot, e));
                Sample(mountClip, tt);
                if (e < 1f) for (int i = 0; i < bones.Length; i++) { bones[i].localRotation = Quaternion.Slerp(entryRot[i], bones[i].localRotation, e); bones[i].localPosition = Vector3.Lerp(entryPos[i], bones[i].localPosition, e); }
                grip.weight = 0f; dyn.TailStep(dt);
                if (timer >= len)
                {
                    clipT = clipEndClimbTime; treeY = clipRootPos.y + clipEndClimbHeight; n = BranchDirH(brIdx);
                    treeRotInit = false; handoffT = -1f; handoffWorld = false; brVisited = true; brIdx = -1;
                    Enter(State.ClimbUp);
                }
                break;
            }
            case State.BranchWalk when brClipT >= 0f:
            {   // the turn-round clip: the root stays put, rig and paw corrections off, eased in from the pose it stood in
                brClipT += dt; float len = Mathf.Min(branchTurnClip.length - 0.01f, branchTurnEnd), tt = Mathf.Min(brClipT, len);
                float e = S5(brClipT / branchTurnBlendIn);
                transform.SetPositionAndRotation(brClipPos, brClipRot);
                Sample(branchTurnClip, tt);
                if (e < 1f) for (int i = 0; i < bones.Length; i++) { bones[i].localRotation = Quaternion.Slerp(brClipR0[i], bones[i].localRotation, e); bones[i].localPosition = Vector3.Lerp(brClipP0[i], bones[i].localPosition, e); }
                grip.weight = 0f; dyn.TailStep(dt); rig.lookTarget = null;
                if (brClipT >= len)
                {   // facing back, a little along: the walk takes over, eased from the clip's last pose in the world
                    if (entryRot == null || entryRot.Length != bones.Length) entryRot = new Quaternion[bones.Length];
                    for (int i = 0; i < bones.Length; i++) entryRot[i] = bones[i].rotation; entryHipsW = HipsT.position;
                    Vector3 f0 = brClipRot * Quaternion.Inverse(ROT0) * Vector3.forward; f0.y = 0f; f0.Normalize();
                    brT = NearestBranchT(brClipPos + f0 * branchTurnShift); BranchTop(brT, out var np, out _);
                    transform.SetPositionAndRotation(np, Quaternion.LookRotation(-f0, Vector3.up) * ROT0);
                    Sample(walk, t); rig.Bind(); brPhase = t; walkBlend = 0f; brNarrowW = 0f; brClipT = -1f; brLookW = 0f; brSettleHold = false;   // it walks on while the pose eases out of the clip (standing through the ease was a stop after every turn)
                    for (int i = 0; i < bones.Length; i++) if (bones[i] == HipsT || bones[i].IsChildOf(HipsT)) bones[i].rotation = entryRot[i];   // this frame is drawn: the clip's last pose
                    HipsT.position = entryHipsW;
                }
                break;
            }
            case State.BranchWalk:
            {   // along the branch's top to near its tip, a stay, turn round, back to the trunk; paws on the bark by the rig's ground casts
                BranchTop(brT, out var cur, out var along);
                Vector3 fw = transform.rotation * Vector3.left; fw.y = 0f; fw.Normalize();
                Vector3 want = brDir > 0 ? along : -along;
                float ang = Vector3.SignedAngle(fw, want, Vector3.up);
                bool settling = walkBlend < 1f && brSettleHold;   // just landed: first out of the crouch, then turn round (turning at once swung the arms 76 cm in a frame)
                // right round (more than 120 degrees): not spun on the spot about its middle - it looks round first, rears a little and
                // swings its front half round over its hind feet (the hips stay where they are, the hands come down on the branch behind)
                bool lookBack = branchTurnClip && brTurnT < 0f && !settling && !brStay && Mathf.Abs(ang) > 120f && brLookW > 0.03f;   // about to turn round: first the head comes back to the front (the clip took it from a sideways look in 0.3 s: 16 degrees a frame)
                if (branchTurnClip && brTurnT < 0f && !settling && !brStay && Mathf.Abs(ang) > 120f && !lookBack)
                {
                    brClipT = 0f; brClipPos = transform.position; brClipRot = transform.rotation;
                    if (brClipR0 == null || brClipR0.Length != bones.Length) { brClipR0 = new Quaternion[bones.Length]; brClipP0 = new Vector3[bones.Length]; }
                    for (int i = 0; i < bones.Length; i++) { brClipR0[i] = bones[i].localRotation; brClipP0[i] = bones[i].localPosition; }
                    break;
                }
                if (!branchTurnClip && brTurnT < 0f && !settling && !brStay && Mathf.Abs(ang) > 120f)   // the hand-made pivot: only without the clip (it started while the clip waited for the head: 46 degrees a frame, the root 1.1 m off)
                {
                    brTurnT = 0f; brTurnSign = ang >= 0f ? 1f : -1f; brTurnFw0 = fw; brTurnRoot0 = transform.position;
                    Vector3 hp0 = HipsT.position; brTurnPivot = new Vector3(hp0.x, brTurnRoot0.y, hp0.z);
                    {   // over the hips the root ends a body length the other way: not past where it may stand (the hands went out over
                        // the tip) nor in before where it gets off - then the pivot slides from the hips towards the root
                        Vector3 arm = brTurnRoot0 - brTurnPivot; arm.y = 0f; float f = 1f;
                        for (int it = 0; it < 6; it++)
                        {
                            float tEnd = NearestBranchT(brTurnRoot0 - 2f * f * arm);
                            if (tEnd <= brEnd + 0.01f && tEnd >= Mathf.Min(brStartT, brEnd) - 0.01f) break;
                            f -= 0.2f; if (f < 0f) { f = 0f; break; }
                        }
                        brTurnPivot = brTurnRoot0 - f * arm;
                    }
                }
                bool turning = brTurnT >= 0f; float rearNow = 0f; Vector3 turnPos = Vector3.zero;
                if (turning)
                {
                    brTurnT += dt; float tu = Mathf.Clamp01(brTurnT / branchTurnTime), te = S5((tu - 0.12f) / 0.88f);   // the head goes first
                    var yaw = Quaternion.AngleAxis(180f * te * brTurnSign, Vector3.up);
                    fw = yaw * brTurnFw0; Vector3 arm0 = brTurnRoot0 - brTurnPivot; arm0.y = 0f;
                    rearNow = branchRear * Mathf.Sin(Mathf.PI * te); brTurnE = te;
                    turnPos = brTurnPivot + yaw * arm0; BranchTop(NearestBranchT(turnPos), out var tb, out _);
                    turnPos.y = Mathf.Lerp(brTurnRoot0.y, tb.y, te) + Mathf.Sin(rearNow * Mathf.Deg2Rad) * arm0.magnitude;
                    brLook = brTurnPivot + want * 3f - Vector3.up * 0.3f; brLookW = Mathf.MoveTowards(brLookW, 1f, dt * 4f);
                    if (tu >= 1f) { brTurnT = -1f; brT = NearestBranchT(turnPos); }
                }
                float turnNow = settling || turning || lookBack ? 0f : branchTurnSpeed;
                if (!turning) fw = Quaternion.AngleAxis(Mathf.Clamp(ang, -turnNow * dt, turnNow * dt), Vector3.up) * fw;
                float sp = brStay || settling || turning || lookBack ? 0f : branchSpeed * Mathf.Clamp01(1.25f - Mathf.Abs(ang) / 60f);
                if (!brStay)
                {   // along the polyline by sp*dt metres
                    float left = sp * dt; int guard = 0;
                    while (left > 1e-5f && guard++ < 8)
                    {
                        float nextT = brDir > 0 ? Mathf.Floor(brT + 1e-3f) + 1f : Mathf.Ceil(brT - 1e-3f) - 1f;   // a hair past a point (6.0000001) made that same point the next one: it walked on the spot for ever nextT = Mathf.Clamp(nextT, 0f, tree.BranchLen(brIdx) - 1);
                        tree.BranchSample(brIdx, brT, out var a, out _); tree.BranchSample(brIdx, nextT, out var b, out _);
                        float seg = Vector3.Distance(a, b); if (seg < 1e-4f) break;
                        float frac = Mathf.Min(1f, left / seg); brT = Mathf.Lerp(brT, nextT, frac); left -= frac * seg; if (frac < 1f) break;
                    }
                    if (brDir > 0 && brT >= brEnd) { brT = brEnd; brStay = true; timer = R(branchStayMin, branchStayMax); }
                    if (brDir < 0 && brT <= brStartT) { brT = brStartT; Enter(State.BranchLeave); break; }
                }
                else
                {
                    timer -= dt; brLookT -= dt;
                    if (brLookT <= 0f)
                    {   // look somewhere else: ahead and down, to the ground, to either side, back along the branch
                        brLookT = R(1.4f, 2.6f); float a = R(-70f, 70f) * Mathf.Deg2Rad; Vector3 f0 = brDir > 0 ? along : -along, l0 = Vector3.Cross(Vector3.up, f0);
                        brLook = cur + (Mathf.Cos(a) * f0 + Mathf.Sin(a) * l0) * 3f + Vector3.up * R(-1.4f, 0.5f);
                    }
                    if (timer <= 0f) { brStay = false; brDir = -1f; }
                }
                lookAt.position = Vector3.Lerp(lookAt.position, brLook, 1f - Mathf.Exp(-4f * dt)); rig.lookTarget = lookAt;
                if (!turning) brLookW = Mathf.MoveTowards(brLookW, brStay ? 1f : 0f, dt * (brStay ? 1.5f : 2.5f)); rig.lookWeight = brLookW;
                brCrouch = Mathf.MoveTowards(brCrouch, brStay ? 1f : 0f, dt * 1.2f);
                BranchTop(brT, out cur, out _);
                if (turning || brTurnT >= 0f || rearNow > 0f) transform.SetPositionAndRotation(turnPos, Quaternion.AngleAxis(-rearNow, Vector3.Cross(Vector3.up, fw)) * Quaternion.LookRotation(fw, Vector3.up) * ROT0);
                else transform.SetPositionAndRotation(cur, Quaternion.LookRotation(fw, Vector3.up) * ROT0);
                if (!settling && !lookBack && (sp > 0.01f || Mathf.Abs(ang) > 5f || turning)) brPhase += dt;   // the walk cycle runs only while it moves or turns: standing still it holds its step, starting again it does not jump
                // standing still out there: all four paws down (the walk's first frame), not the step it happened to stop in - that
                // left one arm stretched out ahead, hanging in the air
                if (brCrouch > 0.001f) BlendClips(walk, brPhase, walk, 0f, Smooth01(brCrouch)); else Sample(walk, brPhase);
                rig.BeginOverlay();
                { float rm = dyn.rollMax; dyn.rollMax = branchRollMax; dyn.Apply(dt); dyn.rollMax = rm; }   // more side to side on a branch: balancing
                HipsT.position -= Vector3.up * (0.04f + 0.03f * Smooth01(brCrouch));   // low on a branch, lower still standing out there
                { var gm = rig.groundMask; rig.groundMask = 0; rig.Solve(dt); rig.groundMask = gm; }   // no ground casts on a branch: they found the limbs ABOVE and it reached 1.2 m up for them. The paws' height comes from the branch's own line below
                if (walkBlend < 1f && entryRot != null)
                {   // just landed on the branch: ease from the clip's crouch into the walk, in the world
                    walkBlend = Mathf.Min(1f, walkBlend + dt / walkBlendIn); float wb = walkBlend * walkBlend * walkBlend * (walkBlend * (6f * walkBlend - 15f) + 10f);
                    var tw = new Quaternion[bones.Length]; for (int i = 0; i < bones.Length; i++) tw[i] = bones[i].rotation; Vector3 th = HipsT.position;
                    for (int i = 0; i < bones.Length; i++) if (bones[i] == HipsT || bones[i].IsChildOf(HipsT)) bones[i].rotation = Quaternion.Slerp(entryRot[i], tw[i], wb);
                    HipsT.position = Vector3.Lerp(entryHipsW, th, wb);
                }
                {   // paws onto the branch's ridge: each one most of the way in towards the centre line, on the round top there
                    // (the walk's stance is as wide as on the ground: on a thin branch the paws were off its sides)
                    LimbsInit(); Vector3 latDir = Vector3.Cross(Vector3.up, along).normalized; brNarrowW = Mathf.Min(1f, brNarrowW + dt / 0.4f);   // eased in: at once it jumped every paw 18 cm
                    for (int k = 0; k < 4; k++)
                    {
                        if (turning && k < 2)
                        {   // the hands swing round through the air, tucked in under the chest (left to the clip they hung straight down)
                            float tk = Mathf.Sin(Mathf.PI * brTurnE); Vector3 tuck = lA[k].position + Vector3.down * 0.3f + fw * 0.14f;
                            var hr = lC[k].rotation; IKPole(lA[k], lB[k], lC[k], Vector3.Lerp(lC[k].position, tuck, tk), LimbPole(k, fw)); lC[k].rotation = hr;
                            continue;
                        }
                        Vector3 pw = lC[k].position; tree.BranchSample(brIdx, brT, out var c0, out var r0);
                        float ac = Vector3.Dot(pw - c0, along); tree.BranchSample(brIdx, Mathf.Clamp(brT + ac / 0.2f, 0f, tree.BranchLen(brIdx) - 1), out var cc, out var rr);
                        {   // never past the branch's measured end: a hand out over the tip hung in the air with the arm dangling. (Not the
                            // same at its start: the line starts a way out from the trunk, the hands by the trunk were dragged out a metre.)
                            float over = Mathf.Max(0f, (brT + ac / 0.2f) - (tree.BranchLen(brIdx) - 1.25f)) * 0.2f;
                            if (over > 0f) pw -= over * along * Smooth01(brNarrowW);
                        }
                        float lat = Vector3.Dot(pw - cc, latDir), lat2 = lat * (1f - branchNarrow * Smooth01(brNarrowW));
                        float top = Mathf.Sqrt(Mathf.Max(0f, rr * rr - Mathf.Min(lat * lat, rr * rr * 0.95f))), top2 = Mathf.Sqrt(Mathf.Max(0f, rr * rr - lat2 * lat2));
                        float lift = Mathf.Max(0f, pw.y - transform.position.y);   // a paw in the air (above the root's level, the rig's flat ground) stays as high above the bark
                        lift *= 1f - Smooth01(brCrouch);   // standing still: every paw down on the bark (the walk's first frame has a hind foot up)
                        Vector3 T = new Vector3(pw.x, cc.y, pw.z) - latDir * (lat - lat2) + Vector3.up * (top2 + lift);
                        T = Vector3.Lerp(pw, T, Smooth01(brNarrowW));   // all of it eased in (the height too)
                        var rot = lC[k].rotation; IKPole(lA[k], lB[k], lC[k], T, LimbPole(k, fw)); lC[k].rotation = rot;
                        tree.BranchSample(brIdx, Mathf.Clamp(brT + ac / 0.2f + 1f, 0f, tree.BranchLen(brIdx) - 1), out var cn, out _);
                        tree.BranchSample(brIdx, Mathf.Clamp(brT + ac / 0.2f - 1f, 0f, tree.BranchLen(brIdx) - 1), out var cp, out _);
                        grip.WrapPaw(k, cc, cn - cp, rr, branchWrap);   // fingers and toes round the branch where the paw is down
                    }
                }
                dyn.TailStep(dt);
                grip.weight = 0f;
                break;
            }
            case State.Walk:
            case State.ToTree:
            {
                // move ON the path: the point navPos slides along the corners (always inside the NavMesh); the body turns
                // to face where it goes, and only moves at full speed once it faces that way (no drift off the mesh edge)
                Vector3 fw = transform.rotation * Vector3.left; fw.y = 0; fw.Normalize();
                Vector3 seg = corners.Count > 0 ? corners[corner] - navPos : Vector3.zero; seg.y = 0;
                while (seg.magnitude < 0.05f && corner < corners.Count - 1) { corner++; seg = corners[corner] - navPos; seg.y = 0; }
                float ang = seg.sqrMagnitude > 1e-6f ? Vector3.SignedAngle(fw, seg, Vector3.up) : 0f;
                fw = Quaternion.AngleAxis(Mathf.Clamp(ang, -turnSpeed * dt, turnSpeed * dt), Vector3.up) * fw;
                float sp = walkSpeed * Mathf.Clamp01(1.25f - Mathf.Abs(ang) / 90f);
                float stepLen = Mathf.Min(sp * dt, seg.magnitude);
                if (seg.sqrMagnitude > 1e-6f) navPos += new Vector3(seg.x, corners[corner].y - navPos.y, seg.z).normalized * stepLen;
                Vector3 to = Vector3.ProjectOnPlane(target - navPos, Vector3.up);
                var pos = Ground(navPos);
                pos.y = Mathf.MoveTowards(transform.position.y, pos.y, Mathf.Max(0.05f, 3f * dt));   // never a jump in height in one frame
                if ((stuck += dt) > 1.5f) { if ((transform.position - lastProgressPos).magnitude < 0.3f) { Enter(state == State.Walk ? State.Idle : State.ToTree); return; } stuck = 0f; lastProgressPos = transform.position; }
                transform.SetPositionAndRotation(pos, Quaternion.LookRotation(fw, Vector3.up) * ROT0);
                if (state == State.ToTree && tree)
                {   // coming to the tree: look up at the trunk, more and more as it gets close
                    float dTree = Vector3.ProjectOnPlane(transform.position - tree.GroundBase, Vector3.up).magnitude;
                    tree.Sample(tree.IndexAtHeight(transform.position.y + lookUpHeight), out var lp, out _, out _);
                    lookAt.position = lp; rig.lookTarget = lookAt; rig.lookWeight = Smooth01(1f - (dTree - 1.5f) / Mathf.Max(0.1f, lookUpFrom - 1.5f));
                }
                else rig.lookTarget = null;
                Sample(walk, t); rig.BeginOverlay(); dyn.Apply(dt); rig.Solve(dt);
                if (walkBlend < 1f && entryRot != null)
                {   // just off the dismount clip: ease from its crouch into the walk, every bone's world turn and the hips' place
                    // (the bones under the hips only: LionRig has no keys in the clips and would keep a blended turn)
                    walkBlend = Mathf.Min(1f, walkBlend + dt / walkBlendIn); float wb = walkBlend * walkBlend * walkBlend * (walkBlend * (6f * walkBlend - 15f) + 10f);
                    var tw = new Quaternion[bones.Length]; for (int i = 0; i < bones.Length; i++) tw[i] = bones[i].rotation; Vector3 th = HipsT.position;
                    for (int i = 0; i < bones.Length; i++) if (bones[i] == HipsT || bones[i].IsChildOf(HipsT)) bones[i].rotation = Quaternion.Slerp(entryRot[i], tw[i], wb);
                    HipsT.position = Vector3.Lerp(entryHipsW, th, wb);
                }
                dyn.TailStep(dt);
                if (to.magnitude < (state == State.ToTree ? 0.15f : 0.4f)) Enter(state == State.Walk ? State.Idle : State.Mount);
                break;
            }
            case State.Idle:
            {   // stands (placeholder until the eat / look-around clips exist)
                Sample(walk, 0f); rig.BeginOverlay(); dyn.Apply(dt); rig.Solve(dt); dyn.TailStep(dt); timer -= dt; if (timer <= 0f) Enter(rnd.NextDouble() < 0.5 ? State.Walk : State.ToTree);
                break;
            }
        }
        if (swT < 1f && swRot != null && (state == State.ClimbUp || state == State.ClimbDown || state == State.TreeRest))
        {
            swT = Mathf.Min(1f, swT + dt / Mathf.Max(0.01f, treeSwitchBlend)); float sw = swT * swT * swT * (swT * (6f * swT - 15f) + 10f);
            var tw = new Quaternion[bones.Length]; for (int i = 0; i < bones.Length; i++) tw[i] = bones[i].rotation; Vector3 th = HipsT.position;
            for (int i = 0; i < bones.Length; i++) if (bones[i] == HipsT || bones[i].IsChildOf(HipsT)) bones[i].rotation = Quaternion.Slerp(swRot[i], tw[i], sw);
            HipsT.position = Vector3.Lerp(swHips, th, sw);
        }
        if (twistOn) twistFix.Apply();   // last: forearm twist bones aim at the wrists (the Blender constraint)
        if (state == State.ClimbUp) { brDbg = "CU br " + brIdx + " visited " + brVisited + " count " + (tree ? tree.BranchCount : -1); if (brIdx >= 0) { tree.Sample(tree.climbTop, out var tpd, out _, out _); brDbg += " treeY " + treeY.ToString("F2") + " hips " + HipsT.position.y.ToString("F2") + " need " + brLandHipsY.ToString("F2") + " ang " + Vector3.Angle(n, BranchDirH(brIdx)).ToString("F0") + " top " + tpd.y.ToString("F2"); } brDbg += " "; }
        else if (state == State.BranchWalk) brDbg = "BR t " + brT.ToString("F2") + " end " + brEnd.ToString("F2") + " start " + brStartT.ToString("F2") + " dir " + brDir + " stay " + brStay + " timer " + timer.ToString("F1") + " len " + tree.BranchLen(brIdx) + " "; else brDbg = "";
        debugText = brDbg + state + " y " + transform.position.y.ToString("0.00") + " to " + Vector3.ProjectOnPlane(target - transform.position, Vector3.up).magnitude.ToString("0.00") + " dy " + (target.y - transform.position.y).ToString("0.00") + " c " + corner + "/" + corners.Count + " | " + grip.debugText;
    }
}
