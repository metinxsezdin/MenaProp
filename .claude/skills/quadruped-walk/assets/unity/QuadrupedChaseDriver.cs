// The animal follows a target over the ground, turning towards it: at a trot while it is far away, slowing to a walk as
// it gets near, and it pounces on the target when it has caught up.
// When the target is at a sharp angle it does not walk a wide arc: it shortens its steps, quickens them and turns
// nearly on the spot, then sets off.
// Animator: a "Move" state that blends walk and trot by the float "Gait" (0 = walk, 1 = trot) and all of that with a
// standing pose by the float "Stride" (1 = full steps, 0 = standing), a "Sit" (played forwards to sit down, backwards
// to get up, by the float "SitDir"), and a "Pounce" (a
// standing pounce: crouch, leap, land, stand up), triggers "Pounce" and "Walk" (QuadrupedDemoBuilder.BuildChase sets it up). QuadrupedRig on the same object does the travel (rootFromPaws),
// keeps the planted paws still while the body turns (footLock) and turns the head to the target.
using UnityEngine;

public class QuadrupedChaseDriver : MonoBehaviour
{
    public Animator animator; public QuadrupedRig rig; public QuadrupedIdle idle; public Transform target;
    [Header("Following")]
    [Tooltip("Fastest the body turns while walking, degrees per second.")]
    public float turnSpeed = 60f;
    [Tooltip("Seconds the shoulders take to get up to turning speed and to settle. Longer = softer.")]
    public float turnEase = 0.22f;
    [Tooltip("Seconds the hips are behind the shoulders, at a walk and at a trot. The difference is the bend of the back: slow turns are made by bending, fast ones by leaning.")]
    public float hipsLagWalk = 0.5f, hipsLagTrot = 0.35f;
    [Tooltip("Fastest it turns while it runs (trot and gallop), degrees per second. A run keeps its speed and swings round in an arc of speed / turning speed; the short steps on the spot are only for standing, walking, or a target inside that arc.")]
    public float runTurnSpeed = 110f;
    [Tooltip("A target faster than this (hip heights per second) counts as on the move: a running animal does not brake for it.")]
    public float movingTarget = 1.5f;
    [Tooltip("Furthest it leans into a turn at a gallop, degrees.")]
    public float runLean = 20f;
    [Tooltip("Tempo of the gallop in the sharpest part of a turn (1 = it does not slow at all).")]
    public float runTurnTempo = 0.85f;
    [Tooltip("Furthest the back bends, degrees between shoulders and hips.")]
    public float maxBend = 38f;
    [Tooltip("Furthest the body leans into a turn, degrees. (It leans by speed x turning speed / g.)")]
    public float maxLean = 12f;
    [Tooltip("Turning speed when the target is at a sharp angle (sharpFrom .. sharpTo degrees off the nose), on short quick steps.")]
    public float sharpTurnSpeed = 95f;
    public float sharpFrom = 25f, sharpTo = 80f;
    [Tooltip("Length of the steps while turning sharply (1 = the gait's own).")]
    public float sharpStride = 0.3f;
    [Tooltip("How much higher than the (shortened) clip the paws are lifted at that stride, so that they really leave the ground.")]
    public float sharpLift = 2.5f;
    [Tooltip("How much quicker those short steps are. Quick steps let the body keep turning: no paw has to wait long for its turn.")]
    public float sharpTempo = 1.35f;
    [Tooltip("Beyond this distance (hip heights) it trots; nearer than walkWithin it walks; in between the two gaits blend.")]
    public float trotBeyond = 6.0f;
    public float walkWithin = 3.4f;
    [Tooltip("Seconds the change of gait takes. Longer = it breaks into the trot more gently.")]
    public float gaitTime = 0.6f;
    [Tooltip("Beyond gallopBeyond (hip heights), and nearly straight ahead, it breaks into a gallop; nearer than gallopWithin it drops back to the trot. Needs a gallop clip (the scene builder sets canGallop).")]
    public bool canGallop = false; public float gallopBeyond = 10f, gallopWithin = 5.5f, gallopAngle = 30f;
    [Tooltip("With a lope clip (Gait 2, the gallop then 3) the run breaks into the lope first and opens out into the gallop over gallopWindUp, and comes back down through it near the target: the speed changes by the clips, not by a slowed tempo (gallopSlow is then not used). The scene builder sets it.")]
    public bool canLope = false;
    [Tooltip("Every clip plays this much faster (Animator.speed). The clips keep the cadence of their reference videos, about half a real fox's (walk 0.75, trot 1.35, gallop 1.85 strides a second against about 1.5, 2.5 and 3): at 1 it all looked like slow motion. The paws still do not slide: the body follows them.")]
    public float playbackSpeed = 1.3f;
    [Tooltip("Seconds over which the body's travel is smoothed while gaits blend (and legs are still changing), and otherwise.")]
    public float travelSmoothBlend = 0.12f, travelSmooth = 0.04f;
    [Tooltip("Each leg changes gait in its own swing (per-leg layers with \"Gait_<leg>\" parameters, made by the scene builder): a planted paw keeps its gait until it lifts. Without, all four legs blend at one moment and a paw lands and lifts again within a few frames.")]
    public bool legsInSwing = false;
    [Tooltip("How fast a leg in the air moves to the new gait, gait steps per second.")]
    public float legGaitRate = 16f;
    [Tooltip("With the lope: the length of its steps when the run starts and just before it drops back to the trot (1 = the clip's). The first half of gallopWindUp lengthens them to full, the second half opens the lope into the gallop; braking goes back the same way. The rhythm stays: changing the speed by the tempo instead (0.35 to 1) looked like slow motion speeding up and slowing down.")]
    public float lopeShort = 0.45f;
    [Tooltip("With the lope: its tempo at the start (the rhythm barely changes).")]
    public float lopeSlow = 0.9f;
    [Tooltip("How many times faster the lope clip goes than the trot as played (fox: 3.8 against 1.2 m/s).")]
    public float lopeOverTrot = 3.2f;
    [Tooltip("Seconds the change to and from the gallop takes. Short: a trot and a gallop put their paws down in a different order, and half of each is neither.")]
    public float gallopTime = 0.2f;
    [Tooltip("Seconds the drop from the gallop back to the trot takes. 0.1 was over before the gaits disagree in one window and dragged 50 cm in the next: keep it about 0.2.")]
    public float gallopTimeOut = 0.2f;
    [Tooltip("Where in the cycle (0..1) the drop from the gallop back to the trot may begin. The two gaits put their paws down in a different order; begun anywhere else, the half-way blend lands where they disagree most and a planted front paw is dragged (fox, straight run, 15 drops: dragged up to 15 cm per drop without it, at most 2.2 with any window from 0.66-0.81 to 0.72-0.87). The decision itself is not delayed: the tempo already changes.")]
    public Vector2 gallopGateOut = new Vector2(0.7f, 0.85f);
    [Tooltip("The same for breaking into the run (the lope, or the gallop without one). Begun anywhere, the body's speed (read from the planted paws) fell from 1.2 to 0.5 m/s for a few frames as the trot and the lope disagreed which paws are down: a visible stall. In 0.3-0.45 (and anywhere from 0.2 to 0.55) it did not fall at all (fox, 12 starts).")]
    public Vector2 gallopGateIn = new Vector2(0.3f, 0.45f);
    [Tooltip("Tempo of the gallop when it starts and just before it ends (1 = full). It winds up from here and slows back to it as the target comes near, so that it never drops from a full gallop straight into a trot.")]
    public float gallopSlow = 0.55f;
    [Tooltip("Seconds to wind up to the full gallop, and the distance before gallopWithin (hip heights) over which it slows.")]
    public float gallopWindUp = 1.0f, gallopBrake = 4.5f;
    [Tooltip("A target nearer than this in front (hip heights) is too close to pounce on: it backs away first, to backTo.")]
    public float backWithin = 0.55f;
    public float backTo = 0.95f;
    [Header("Pounce (from the clip)")]
    [Tooltip("How far ahead of where it stands the front paws come down, in hip heights.")]
    public float landAhead = 1.15f;
    [Tooltip("It pounces when the target is this close to that spot (hip heights) and nearly straight ahead.")]
    public float reach = 0.35f;
    public float aimAngle = 12f;
    [Tooltip("While it crouches: a target that has moved further off the nose than this (degrees), or out of reach, is followed on foot again instead.")]
    public float giveUpAngle = 22f;
    [Tooltip("The leap is stretched or shortened by up to this much (hip heights) so that it comes down ON the target.")]
    public float stretch = 0.6f;
    [Tooltip("After a pounce it waits until the target has moved this far (hip heights) before it sets off again.")]
    public float moveAway = 0.6f;
    [Tooltip("Seconds it stands over the target before it sits down. It gets up again when the target moves.")]
    public float sitAfter = 3f;
    [Tooltip("Seconds it sits before it lies down. Needs a lie-down clip (the scene builder sets canLie).")]
    public float lieAfter = 8f; public bool canLie = false;
    [Header("Gaze")]
    [Tooltip("Furthest the head turns to the target while moving, and while standing or sitting over it. Over it the target is at its feet: turning all the way there bends the neck 55 degrees down and its skin stretches; a sitting animal mostly looks down with its eyes.")]
    public float lookAngleMoving = 70f;
    public float lookAngleResting = 30f;

    [System.NonSerialized] public int pounces; [System.NonSerialized] public float lastMiss = -1f, landedAhead; [System.NonSerialized] public string state = "walk";
    [System.NonSerialized] public float gallop, gait, stride = 1f, dir = 1f; float dirVel, waitT, gallopVel, wind, pace, sitT, stillT = 1f; Vector3 lastTarget; bool seenTarget; bool backing, galloping, gallopOn; float lopeToGallop, lopeVel; float[] legGait; float lastGaitParam;
    Vector3 extra, pouncedAt, setOff, setOffFacing; float flown, gaitVel, strideVel, sharp, sharpVel, frontRate, frontVel, hold = 1f, leanVel; Vector3 lastPos; bool airSeen, landed;

    void Update() { Step(Time.deltaTime); }

    // Each leg follows the body's gait only while it is in the air; snap = all at once (setting off, other states).
    void LegGaits(float target, float dt, bool snap)
    {
        if (!legsInSwing || rig == null || rig.legs == null) return;
        if (legGait == null || legGait.Length != rig.legs.Count) { legGait = new float[rig.legs.Count]; snap = true; }
        for (int k = 0; k < rig.legs.Count; k++)
        {
            if (snap || !rig.legs[k].planted) legGait[k] = snap ? target : Mathf.MoveTowards(legGait[k], target, legGaitRate * Mathf.Max(0.1f, playbackSpeed) * dt);
            animator.SetFloat("Gait_" + rig.legs[k].name, legGait[k]);
        }
    }

    // From standing or sitting into the walk. Towards something at a sharp angle the first steps are already the short
    // quick ones: easing into them from a slow walk left the last paw standing for 0.8 s while the body turned.
    void SetOff(float ang)
    {
        sharp = Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(sharpFrom, sharpTo, Mathf.Abs(ang))); sharpVel = 0f;
        galloping = false; gallopOn = false; gallop = 0f; lopeToGallop = 0f; lopeVel = 0f; gallopVel = 0f; gait = sharp; gaitVel = 0f; animator.SetFloat("Gait", gait); LegGaits(gait, 0f, true); stride = 0.3f; strideVel = 0f; animator.SetFloat("Stride", stride);
        dir = 1f; dirVel = 0f; backing = false; animator.SetFloat("Dir", 1f); frontRate = 0f; frontVel = 0f; hold = 1f;
    }

    public void Step(float dt)
    {
        if (!animator || !rig || !target) return;
        animator.speed = playbackSpeed;
        rig.lookTarget = target;
        var st = animator.GetCurrentAnimatorStateInfo(0); bool trans = animator.IsInTransition(0);
        Vector3 up = transform.up, f = rig.Facing, to = target.position - transform.position; to -= up * Vector3.Dot(to, up);
        float hip = rig.HipHeight, dist = to.magnitude, ang = dist > 1e-4f ? Vector3.SignedAngle(f, to, up) : 0f;

        // The body's travel comes from the planted paws. While two gaits blend, which paw counts as down flickers and the
        // travel jitters (up to 2.4 m/s between two frames): smoothed 0.12 s then. At other times 0.04: 0.12 made the body lag
        // the paws, and on hills, where the speed keeps changing, the lag pulled a galloping front paw out of its lock (13 cm in a frame).
        bool legsBehind = false; if (legGait != null) foreach (var lg in legGait) if (Mathf.Abs(lg - lastGaitParam) > 0.02f) legsBehind = true;
        bool blending = state == "walk" && gallop > 0.02f && gallop < 0.98f;   // where the jitter was: the trot and the run blending
        rig.keepSpeedInAir = state == "walk"; rig.travelSmoothing = state != "walk" ? 0f : blending ? travelSmoothBlend : travelSmooth;
        if (state != "walk") rig.stepLift = Mathf.MoveTowards(rig.stepLift, 1f, 4f * dt);
        // the bend and the lean go out whenever it is not walking
        if (state != "walk") { frontRate = 0f; frontVel = 0f; rig.bend = Mathf.MoveTowards(rig.bend * Mathf.Exp(-dt / 0.2f), 0f, 4f * dt); }
        float speed = dt > 0f ? Vector3.Dot(transform.position - lastPos, f) / dt : 0f; lastPos = transform.position;
        float wantLean = state == "walk" ? Mathf.Clamp(Mathf.Atan(Mathf.Max(0f, speed) * frontRate * Mathf.Deg2Rad / 9.81f) * Mathf.Rad2Deg * 1.3f, -Mathf.Lerp(maxLean, runLean, gallop), Mathf.Lerp(maxLean, runLean, gallop)) : 0f;
        pace = Mathf.Lerp(pace, Mathf.Max(0f, speed), 1f - Mathf.Exp(-dt / 0.15f));
        rig.lean = Mathf.SmoothDamp(rig.lean, wantLean, ref leanVel, 0.25f, 60f, dt);
        bool resting = state == "wait" || state == "sit" || state == "getup" || state == "lie" || state == "situp";
        rig.lookMaxAngle = Mathf.MoveTowards(rig.lookMaxAngle, resting ? lookAngleResting : lookAngleMoving, 60f * dt);
        if (idle) { idle.weight = resting ? 1f : 0f; idle.liveliness = resting ? 1f : 0.2f; idle.shiftScale = state == "wait" ? 1f : state == "lie" || state == "situp" ? 0.05f : 0.25f; }
        if (state == "walk")
        {
            // How sharp the turn is. A gait clip only goes straight, so the turning circle is speed / turning speed: at a
            // walk and 45 degrees a second that is 0.9 m, and a ball nearer than that was circled. For a sharp turn the
            // steps are made short and quick (trot rhythm, a third of the stride) and the body turns twice as fast:
            // a circle of about 0.3 m. Quick steps matter - each planted paw is held where it is while the body turns
            // over it, and a long stance would have to drag it.
            // Running it does none of that: it keeps its speed and swings round. `room` says whether it can: the target must
            // lie outside the circle the run makes (diameter 2 x speed / turning speed), or it would be circled for ever.
            float run = Mathf.InverseLerp(1.2f, 1.9f, pace / hip), a = Mathf.Min(90f, Mathf.Abs(ang)) * Mathf.Deg2Rad, circle = 2f * pace / (runTurnSpeed * 0.8f * Mathf.Deg2Rad) * Mathf.Sin(a);
            // A target on the move is not caught yet, however near it passes: no braking for it until it has been (nearly) still
            // for a moment. Pulled past the nose, the ball otherwise stopped the run every time.
            Vector3 tv = target.position - lastTarget; tv -= up * Vector3.Dot(tv, up); lastTarget = target.position;
            stillT = seenTarget && tv.magnitude > movingTarget * hip * dt ? 0f : stillT + dt; seenTarget = true; bool onTheMove = stillT < 0.25f && run > 0.5f;
            bool room = run > 0f && (onTheMove || (dist > 1.15f * circle && dist > walkWithin * hip));
            sharp = Mathf.SmoothDamp(sharp, room ? 0f : Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(sharpFrom, sharpTo, Mathf.Abs(ang))), ref sharpVel, 0.15f, 10f, dt);
            float top = Mathf.Max(Mathf.Lerp(turnSpeed, sharpTurnSpeed, sharp), Mathf.Lerp(turnSpeed, runTurnSpeed, run));
            // The SHOULDERS turn to the target; the hips come after them, and the back bends by the difference (head first
            // by the gaze, then shoulders, then hips). The rate itself is eased, so a turn starts and ends softly.
            float off = Mathf.DeltaAngle(rig.bend, ang), want = Mathf.Clamp(off * 2.5f, -top, top);
            // The body waits for its paws: when a planted one is near the end of its reach the turn slows until that paw
            // has stepped. Without it, setting off from a stand dragged the paw whose turn to step came last.
            hold = Mathf.Lerp(hold, 1f - Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(0.55f, 1f, rig.TurnStrain(frontRate))), 1f - Mathf.Exp(-dt / 0.06f));
            frontRate = Mathf.SmoothDamp(frontRate, want, ref frontVel, turnEase, 2000f, dt);
            float hipsRate = rig.bend / Mathf.Lerp(hipsLagWalk, hipsLagTrot, gait * (1f - sharp)), fr = frontRate * hold; hipsRate *= hold;
            rig.bend = Mathf.Clamp(rig.bend + (fr - hipsRate) * dt, -maxBend, maxBend);
            transform.Rotate(up, hipsRate * dt, Space.World);
            float along = Vector3.Dot(to, f);
            // Too close to pounce on (under the chest): step back first. The walk played backwards; the travel follows by
            // itself, because the planted paws now move forward under the body.
            if (!backing && Mathf.Abs(ang) < 70f && along < backWithin * hip) backing = true;
            else if (backing && (along > backTo * hip || Mathf.Abs(ang) > 100f)) backing = false;
            // the wind-up counts from when the run has really come in (the change waits for its gate), not from the decision
            wind = galloping ? (gallop > 0.9f || !canLope ? Mathf.MoveTowards(wind, 1f, dt / Mathf.Max(0.05f, gallopWindUp)) : wind) : 0f;
            float open = Mathf.Min(wind, onTheMove ? 1f : Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(gallopWithin * hip, (gallopWithin + gallopBrake) * hip, dist)));   // 0 = lope (or slow gallop), 1 = full gallop
            lopeToGallop = Mathf.SmoothDamp(lopeToGallop, galloping ? Mathf.Clamp01(open * 2f - 1f) : 0f, ref lopeVel, 0.3f, 10f, dt);
            float turnTempo = Mathf.Lerp(1f, runTurnTempo, Mathf.InverseLerp(20f, 90f, Mathf.Abs(ang))), tempo;
            // With the lope the tempo follows the blend: the trot's while the trot still has the weight (the change may be
            // waiting for its gate), the slow lope's as the lope takes over. Switched at the decision, the trot itself slowed
            // to a third and the lope then shot it forward.
            if (canLope)
            {
                // The blend's own speed is between the trot's and the lope's (lopeOverTrot times as fast); the tempo is set so that
                // the SPEED goes from the trot's to the slow lope's evenly, not the tempo.
                float tTrot = Mathf.Lerp(1f, sharpTempo, sharp), tLope = (galloping ? Mathf.Lerp(lopeSlow, 1f, Mathf.Clamp01(open * 2f)) : lopeSlow) * turnTempo;
                tempo = Mathf.Lerp(tTrot, tLope, gallop);
            }
            else tempo = galloping ? Mathf.Lerp(gallopSlow, 1f, open) * turnTempo : gallop > 0.05f ? 1.25f : Mathf.Lerp(1f, sharpTempo, sharp);
            // while the trot and the lope blend, the tempo must keep up with the weight or the lope runs at the trot's tempo for a moment
            dir = Mathf.SmoothDamp(dir, backing ? -0.8f : tempo, ref dirVel, canLope && gallop > 0.02f && gallop < 0.98f ? 0.02f : 0.2f, 40f, dt); animator.SetFloat("Dir", dir);
            // far away: trot. The gait is eased, never switched, so it breaks into the trot and drops back to the walk softly.
            float wantGait = Mathf.Max(sharp, onTheMove ? gait : Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(walkWithin * hip, trotBeyond * hip, dist)));
            gait = Mathf.SmoothDamp(gait, wantGait, ref gaitVel, gaitTime, 10f, dt);
            if (!galloping) galloping = canGallop && gait > 0.85f && sharp < 0.1f && dist > gallopBeyond * hip && (Mathf.Abs(ang) < gallopAngle || room);
            else if (!onTheMove && dist < gallopWithin * hip || (Mathf.Abs(ang) > gallopAngle * 1.6f && !room)) galloping = false;
            // The blend itself starts only inside the gate (or at once if a change is already half done, or out of the Move state).
            float ph = st.normalizedTime - Mathf.Floor(st.normalizedTime);
            Vector2 g = galloping ? gallopGateIn : gallopGateOut;
            bool gate = g.x <= g.y ? ph >= g.x && ph <= g.y : ph >= g.x || ph <= g.y;
            if (galloping != gallopOn && (gate || !st.IsName("Move") || (gallop > 0.02f && gallop < 0.98f))) gallopOn = galloping;
            gallop = Mathf.SmoothDamp(gallop, gallopOn ? 1f : 0f, ref gallopVel, (gallopOn ? gallopTime : gallopTimeOut) / Mathf.Max(0.1f, playbackSpeed), 20f, dt);   // the change takes the same share of a cycle at any playback speed if (gallop < 0.002f && !gallopOn) gallop = 0f;
            float gaitParam = gallop > 0f ? Mathf.Max(gait, Mathf.Clamp01(gallop * 4f)) + gallop + (canLope ? gallop * lopeToGallop : 0f) : gait;
            animator.SetFloat("Gait", gaitParam); lastGaitParam = gaitParam; LegGaits(gaitParam, dt, false);
            // with the lope its steps are short at first and lengthen as it winds up (and shorten again as it brakes)
            float runStride = canLope ? Mathf.Lerp(1f, galloping ? Mathf.Lerp(lopeShort, 1f, Mathf.Clamp01(open * 2f)) : lopeShort, gallop) : 1f;
            stride = Mathf.SmoothDamp(stride, Mathf.Lerp(1f, sharpStride, sharp) * runStride, ref strideVel, canLope && gallop > 0.02f && gallop < 0.98f ? 0.02f : 0.25f, 40f, dt); animator.SetFloat("Stride", stride);
            rig.stepLift = Mathf.Lerp(sharpLift, 1f, Mathf.InverseLerp(sharpStride, 1f, stride));
            if (st.IsName("Move") && !trans && !backing && dir > 0.85f && gallop < 0.02f && gait < 0.2f && stride > 0.85f && Mathf.Abs(ang) < aimAngle && Mathf.Abs(rig.bend) < 12f && along < (landAhead + reach) * hip)
            {
                animator.ResetTrigger("Walk"); animator.SetTrigger("Pounce"); state = "pounce"; pounces++; lastMiss = -1f;
                Vector3 land = transform.position + f * (landAhead * hip);                    // where the clip alone would come down
                extra = target.position - land; extra -= up * Vector3.Dot(extra, up); extra = Vector3.ClampMagnitude(extra, stretch * hip);
                flown = 0f; airSeen = false; landed = false; setOff = transform.position; setOffFacing = f;
            }
        }
        else if (state == "pounce")
        {
            bool inPounce = st.IsName("Pounce");
            // Still crouching and the target has gone: let it be and walk after it. (It used to square up to it whatever the
            // angle: the whole body swung round at 60 degrees a second on four planted paws.)
            if (inPounce && !trans && !airSeen && rig.PawsDown >= 2 && st.normalizedTime < 0.3f && (Mathf.Abs(ang) > giveUpAngle || dist > (landAhead + stretch + 0.5f) * hip))
            {
                animator.ResetTrigger("Pounce"); animator.SetTrigger("Walk"); state = "walk"; pounces--; SetOff(ang); return;
            }
            if (inPounce && !airSeen && rig.PawsDown > 0 && Mathf.Abs(ang) > 2f && st.normalizedTime < 0.2f)
                transform.Rotate(up, Mathf.Clamp(ang * 2f, -20f, 20f) * dt, Space.World);     // square up to it, a little
            if (inPounce && rig.PawsDown == 0) airSeen = true;
            if (inPounce && airSeen && !landed)
            {
                if (rig.PawsDown == 0 && flown < 1f)                                          // in the air: the stretch is added here, where no paw can slide
                {
                    float step = Mathf.Min(1f - flown, dt / 0.40f); flown += step; transform.position += extra * step;
                }
                else if (rig.PawsDown >= 2)
                {
                    landed = true; pouncedAt = target.position;
                    Vector3 paws = Vector3.zero; int n = 0;
                    foreach (var L in rig.legs) if (L.name.StartsWith("arm_")) { paws += L.toe.position; n++; }
                    if (n > 0) { Vector3 d = paws / n - target.position; d -= up * Vector3.Dot(d, up); lastMiss = d.magnitude; landedAhead = Vector3.Dot(paws / n - setOff, setOffFacing) / hip; }
                }
            }
            if (inPounce && !trans && st.normalizedTime >= 0.98f) { state = "wait"; waitT = 0f; }
        }
        else if (state == "lie" || state == "situp")                                          // lying; when the target moves: sit up, then get up
        {
            Vector3 moved = target.position - pouncedAt; moved -= up * Vector3.Dot(moved, up); bool inLie = st.IsName("Lie") && !trans;
            if (state == "lie")
            {
                if (inLie && st.normalizedTime >= 1f) animator.SetFloat("LieDir", 0f);
                if (moved.magnitude > moveAway * hip && inLie) { animator.SetFloat("LieDir", -1.4f); state = "situp"; }
            }
            else if (inLie && st.normalizedTime <= 0.03f) { animator.SetFloat("LieDir", 0f); animator.SetFloat("SitDir", -1.2f); animator.ResetTrigger("Lie"); animator.SetTrigger("SitUp"); state = "getup"; }
        }
        else if (state == "sit" || state == "getup")
        {
            Vector3 moved = target.position - pouncedAt; moved -= up * Vector3.Dot(moved, up); bool inSit = st.IsName("Sit") && !trans;
            if (state == "sit")
            {
                if (inSit && st.normalizedTime >= 1f) { animator.SetFloat("SitDir", 0f); sitT += dt; }        // down: hold there (the state's clock would run on)
                if (moved.magnitude > moveAway * hip && inSit) { animator.SetFloat("SitDir", -1.2f); state = "getup"; }
                else if (canLie && inSit && sitT > lieAfter) { animator.SetFloat("LieDir", 1f); animator.ResetTrigger("SitUp"); animator.SetTrigger("Lie"); state = "lie"; }
            }
            else if (inSit && st.normalizedTime <= 0.03f)                                     // up again: off after it
            {
                animator.SetFloat("SitDir", 0f); animator.ResetTrigger("Pounce"); animator.ResetTrigger("Sit"); animator.SetTrigger("Walk"); state = "walk";
                SetOff(ang);
            }
        }
        else if (state == "wait")                                                             // standing over it: off again only when it moves away
        {
            Vector3 moved = target.position - pouncedAt; moved -= up * Vector3.Dot(moved, up); waitT += dt;
            if (moved.magnitude <= moveAway * hip && waitT > sitAfter && st.IsName("Pounce") && !trans)
            {
                animator.SetFloat("SitDir", 1f); animator.SetTrigger("Sit"); state = "sit"; sitT = 0f;
            }
            else if (moved.magnitude > moveAway * hip) { animator.ResetTrigger("Pounce"); animator.SetTrigger("Walk"); state = "walk"; SetOff(ang); }
        }
    }
}
