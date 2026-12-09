// Sandbox: the P2 monkey follows the ball like the fox chase scene. On all fours QuadrupedRig does the travel (rootFromPaws)
// and keeps the planted hands and feet still (footLock); Space makes it stand up and follow on two legs, Space again
// drops it back on all fours. On two legs (and while rising / dropping) the rig is off and the monkey moves at the clip's
// ground speed. Near the ball it slows its clip down to a stop. Far from the ball, with it ahead, it runs (QuadRun bound).
using UnityEngine;

public class MonkeyChaseDriver : MonoBehaviour
{
    public enum State { Quad, Rise, Biped, Drop }
    public Animator animator; public QuadrupedRig rig; public Transform target;
    public State state = State.Quad;
    public float turnSpeed = 90f, stopDistance = 0.9f, goDistance = 1.4f, fade = 0.15f;
    public float riseSpeed = 0.78f, bipedSpeed = 1.22f, dropSpeed = 0.91f, riseLength = 43f / 30f, dropLength = 25f / 30f;
    public float runDistance = 6f, walkDistance = 4f, runAngle = 40f, runFade = 0.2f;   // run beyond runDistance with the ball within runAngle, back to the walk under walkDistance
    public QuadrupedFollowCam followCam; public float camLagWalk = 0.6f, camLagRun = 0.15f;   // a 0.6 s camera lag is 4 m behind at running speed
    public LayerMask obstacleMask = 0;    // tall things to go round (tree trunks); 0 = none. Rocks are ground, not obstacles
    public float avoidRadius = 0.45f, lookAheadTime = 1.1f;
    public LayerMask lowMask = 0;         // low things to leap over while running (logs); walking steps on them (they are in the rig's groundMask too)
    public LayerMask groundOnly = 1;      // the bare ground, to measure the height a log lies at
    public float leapMin = 0.9f, leapMax = 4.3f, leapLength = 33f / 30f, leapFade = 0.04f;   // a log this far ahead at the start of a run cycle is leapt
    // The log leap (LeapLog, copied from the reference): run onto a big log lying along the way, crouch, long leap, land on its
    // low end, run on. The clip carries the heights; the body moves at the clip's own measured speed (leapLogSpeed, m/s per clip
    // frame), and the approach frames are sped up or slowed so the log's near end comes where the clip expects it.
    public LayerMask bigLogMask = 0; public float[] leapLogSpeed; public float leapLogFront = 3.51f, leapLogLength = 109f / 30f; public int leapLogApproach = 20;
    public MonkeyRunTurn runTurn = new MonkeyRunTurn();   // curves, lean, bend and the leading hand while running
    public float nearDistance = 3f;       // closer than this the monkey steps sideways / backwards instead of turning round
    float t, pace = 1f, pendingRise = -1f, avoidSign = 0f, leapT = -1f, lastPhase = 0f; string leapFrom = ""; float llT = -1f, llScale = 1f; string llFrom = ""; bool moving = true; Vector3 faceLocal; string quadClip = "QuadWalk";
    Vector3 Facing { get { var f = transform.TransformDirection(faceLocal); f.y = 0f; return f.normalized; } }

    public void Start() { faceLocal = transform.InverseTransformDirection(rig.Facing); Enter(State.Quad, 0f); }

    void Enter(State s, float d)
    {
        state = s; t = 0f;
        rig.enabled = s == State.Quad; if (s == State.Quad) rig.Bind();
        if (s == State.Quad) quadClip = "QuadWalk";
        animator.CrossFadeInFixedTime(s == State.Quad ? "QuadWalk" : s == State.Rise ? "Rise" : s == State.Biped ? "BipedWalk" : "Drop", d);
    }

    bool Pressed()
    {
#if ENABLE_INPUT_SYSTEM && !ENABLE_LEGACY_INPUT_MANAGER
        var k = UnityEngine.InputSystem.Keyboard.current; return k != null && k.spaceKey.wasPressedThisFrame;
#else
        return Input.GetKeyDown(KeyCode.Space);
#endif
    }

    void Update() { Step(Time.deltaTime, Pressed()); }

    // Steer round obstacles: if the way to the ball is blocked within the next lookAheadTime seconds of travel, try headings
    // further and further to one side (the side chosen first is kept while it stays blocked, so it does not dither) and take
    // the first clear one. Returns the new angle to steer to (deg, + = right).
    float Avoid(Vector3 dir, float dist, Vector3 fw, float side)
    {
        float speed = state == State.Quad && IsRun(quadClip) ? runTurn.groundSpeed : 1.3f;
        float look = Mathf.Min(dist, Mathf.Max(2.5f, speed * lookAheadTime));
        Vector3 o = transform.position + Vector3.up * 0.5f;
        if (!Physics.SphereCast(o, avoidRadius, dir, out RaycastHit hit, look, obstacleMask, QueryTriggerInteraction.Ignore)) { avoidSign = 0f; return side; }
        if (avoidSign == 0f) avoidSign = Vector3.SignedAngle(dir, hit.point - o, Vector3.up) > 0f ? -1f : 1f;   // go round on the side away from the hit
        for (int k = 1; k <= 8; k++)
            foreach (float sgn in new[] { avoidSign, -avoidSign })
            {
                Vector3 d = Quaternion.AngleAxis(sgn * 15f * k, Vector3.up) * dir;
                if (!Physics.SphereCast(o, avoidRadius, d, out _, look, obstacleMask, QueryTriggerInteraction.Ignore)) { avoidSign = sgn; return Vector3.SignedAngle(fw, d, Vector3.up); }
            }
        return side;
    }

    static bool IsRun(string c) { return c == "QuadRun" || c == "QuadRunR"; }
    public bool Leaping { get { return leapT >= 0f; } }
    public bool LeapLogging { get { return llT >= 0f; } }
    public float LeapLogTime { get { return llT; } }   // seconds into the LeapLog clip (-1 = not in it)
    float LlScale { get { return 1f; } }   // the clip always plays at its own speed (a slowed start read as slow motion)
    public float leapLogSync = 0.5f;           // m/s the body may gain or lose on the run-up so the log comes where the clip expects it
    public float LeapLogSyncError { get; private set; }

    float BigLogAhead(Vector3 fw, float far = 7f)
    {
        for (float d = 0.3f; d <= far; d += 0.05f)
        {
            Vector3 p = transform.position + fw * d;   // look down onto the log from above
            if (Physics.Raycast(p + Vector3.up * 2f, Vector3.down, 4f, bigLogMask, QueryTriggerInteraction.Ignore)) return d;
        }
        return -1f;
    }
    // While running towards a big log: the clip can only start at a run cycle's start, so the log must then lie leapLogFront
    // ahead. A run cycle covers a fixed distance; whatever is left over is made up on the run-up by moving the body a little
    // faster or slower (at most leapLogSync m/s) while the foot lock keeps the planted paws where they are.
    void LeapLogSyncStep(float dt)
    {
        LeapLogSyncError = 0f;
        if (bigLogMask.value == 0 || leapLogSpeed == null || leapLogSpeed.Length == 0 || !IsRun(quadClip) || animator.IsInTransition(0)) return;
        float d = BigLogAhead(Facing, 25f); if (d < 0f) return;
        float cyc = 16f / 30f * runTurn.groundSpeed, ph = animator.GetCurrentAnimatorStateInfo(0).normalizedTime % 1f;
        float atWrap = d - (1f - ph) * cyc;                                   // log distance at the next cycle start
        float e = Mathf.Repeat(atWrap - leapLogFront + cyc * 0.5f, cyc) - cyc * 0.5f;   // + = the log will be too far
        if (atWrap < leapLogFront - cyc * 0.5f) return;                      // too late for this log
        LeapLogSyncError = e;
        transform.position += Facing * Mathf.Clamp(e * 4f, -leapLogSync, leapLogSync) * dt;
    }
    bool TryLeapLog(float ph)
    {
        if (bigLogMask.value == 0 || leapLogSpeed == null || leapLogSpeed.Length == 0) return false;
        float d = BigLogAhead(Facing); if (d < 0f || Mathf.Abs(d - leapLogFront) > 0.6f) return false;
        llScale = 1f;
        llFrom = quadClip; string c = quadClip == "QuadRunR" ? "LeapLogR" : "LeapLog";
        animator.CrossFade(c, 0.02f, 0, ph * 16f / (leapLogLength * 30f)); quadClip = c; llT = ph * 16f / 30f; rig.rootFromPaws = false;
        rig.enabled = false;   // the clip as it is: the rig's own leg IK re-bent the stretched leap (toes in place, elbows / knees / wrists not)
        return true;
    }
    void LeapLogStep(float dt)
    {
        int f = Mathf.Clamp((int)(llT * 30f), 0, leapLogSpeed.Length - 1); float s = LlScale;
        transform.position += Facing * leapLogSpeed[f] * s * pace * dt; llT += dt * s * pace;
        if (llT >= leapLogLength - leapFade) { animator.CrossFadeInFixedTime(llFrom, leapFade, 0, 0f); quadClip = llFrom; llT = -1f; rig.enabled = true; rig.Bind(); rig.footLock = false; handOver = 0.6f; }
    }
    // After the log leap the rig comes back with no memory of where the paws stand: for handOver seconds the body keeps the
    // run's speed by itself (a stall and a 12 m/s jump otherwise), then the planted paws carry it again.
    float handOver = 0f;
    void HandOverStep(float dt)
    {
        if (handOver <= 0f) return;
        handOver -= dt;
        if (handOver <= 0f) { rig.rootFromPaws = true; rig.footLock = true; return; }   // from this frame the rig moves the body (not both) and holds the paws again
        transform.position += Facing * runTurn.groundSpeed * pace * dt;
    }

    // The leap clips start and end on the run's first frame: it begins when the run cycle wraps (all paws where the clip expects
    // them) with a log 1.6-4 m ahead, and the run takes over again at its own frame 0 when the leap ends.
    void LeapStep(float dt)
    {
        if (leapT >= 0f)
        {
            leapT += dt * animator.speed;
            if (leapT >= leapLength - leapFade) { animator.CrossFadeInFixedTime(leapFrom, leapFade, 0, 0f); quadClip = leapFrom; leapT = -1f; }
            return;
        }
        if (!IsRun(quadClip) || animator.IsInTransition(0) || lowMask.value == 0) { lastPhase = 0f; return; }
        LeapLogSyncStep(dt);
        float ph = animator.GetCurrentAnimatorStateInfo(0).normalizedTime % 1f; bool wrapped = ph < lastPhase; lastPhase = ph;
        if (!wrapped) return;
        if (TryLeapLog(ph)) return;
        // probe along the ground ahead (a flat cast at hip height passes over a log lying downhill)
        Vector3 fw = Facing; bool log = false;
        for (float d = leapMin; d <= leapMax && !log; d += 0.25f)
        {
            Vector3 p = transform.position + fw * d; float gy = p.y;
            if (Physics.Raycast(p + Vector3.up * 3f, Vector3.down, out RaycastHit g, 8f, groundOnly, QueryTriggerInteraction.Ignore)) gy = g.point.y;
            log = Physics.CheckSphere(new Vector3(p.x, gy + 0.25f, p.z), 0.3f, lowMask, QueryTriggerInteraction.Ignore);
        }
        if (log)
        {
            leapFrom = quadClip; string leap = quadClip == "QuadRunR" ? "LeapR" : "Leap";
            animator.CrossFade(leap, 0.02f, 0, ph * 16f / 33f); quadClip = leap; leapT = ph * 16f / 30f;
        }
    }

    public void Step(float dt, bool toggle)
    {
        t += dt;
        // Space while running: drop to the walk first, stand up a moment later (rising straight out of the bound dragged the hands 13 cm)
        if (toggle && state == State.Quad && IsRun(quadClip)) { animator.CrossFadeInFixedTime("QuadWalk", runFade); quadClip = "QuadWalk"; pendingRise = 0.35f; toggle = false; }
        if (pendingRise >= 0f) { pendingRise -= dt; if (pendingRise < 0f && state == State.Quad) Enter(State.Rise, fade); }
        if (toggle) { if (state == State.Quad) Enter(State.Rise, fade); else if (state == State.Biped) Enter(State.Drop, fade); }
        if (state == State.Rise && t >= riseLength - fade) Enter(State.Biped, fade);
        else if (state == State.Drop && t >= dropLength - fade) Enter(State.Quad, fade);

        // follow: turn towards the ball, slow the steps down to a stop near it (not during the rise / drop)
        Vector3 to = target.position - transform.position; to.y = 0f; float dist = to.magnitude;
        Vector3 fw = Facing; fw.y = 0f; fw.Normalize();
        float side = dist > 1e-3f ? Vector3.SignedAngle(fw, to / dist, Vector3.up) : 0f;   // + = ball to the right
        if (obstacleMask.value != 0 && dist > 1e-3f && (state == State.Quad || state == State.Biped)) side = Avoid(to / dist, dist, fw, side);
        HandOverStep(dt);
        if (state == State.Quad && LeapLogging) { LeapLogStep(dt); rig.keepSpeedInAir = true; }
        else if (state == State.Quad && Leaping) { LeapStep(dt); rig.keepSpeedInAir = true; }
        else if (state == State.Quad)
        {
            bool running = IsRun(quadClip);
            string want = (running ? dist > walkDistance && Mathf.Abs(side) < 2f * runAngle : dist > runDistance && Mathf.Abs(side) < runAngle) ? (running ? quadClip : runTurn.rate > 0f ? "QuadRunR" : "QuadRun") : "QuadWalk";
            if (dist < nearDistance && moving) want = Mathf.Abs(side) > 135f ? "BackWalk" : side > 50f ? "RightWalk" : side < -50f ? "LeftWalk" : "QuadWalk";
            if (want != quadClip) { animator.CrossFadeInFixedTime(want, IsRun(want) || IsRun(quadClip) ? runFade : 0.3f); quadClip = want; }
            else if (running) { var lead = runTurn.Lead(animator, quadClip, dt); if (lead != null) quadClip = lead; }
            rig.keepSpeedInAir = IsRun(quadClip);
            LeapStep(dt);   // the bound has a flight, and right after the walk the rig has not learnt where the running paws stand
        }
        bool stepping = state == State.Quad && (Leaping || LeapLogging || (quadClip != "QuadWalk" && !IsRun(quadClip)));
        if (dist > 1e-3f && !stepping)
        {
            float ang = side;
            bool run = state == State.Quad && IsRun(quadClip);
            float turn = run ? ang : Mathf.Clamp(ang, -turnSpeed * dt, turnSpeed * dt) * (state == State.Rise || state == State.Drop ? 0.3f : 1f);
            turn = runTurn.Step(rig, turn, pace, dt, run);
            transform.rotation = Quaternion.AngleAxis(turn, Vector3.up) * transform.rotation;
        }
        else runTurn.Step(rig, 0f, pace, dt, false);
        if (moving && dist < stopDistance) moving = false; else if (!moving && dist > goDistance) moving = true;
        bool transit = state == State.Rise || state == State.Drop;
        pace = Mathf.MoveTowards(pace, moving || transit ? 1f : 0f, 1.5f * dt);
        animator.speed = pace * LlScale;
        if (followCam) followCam.lag = Mathf.Lerp(followCam.lag, state == State.Quad && IsRun(quadClip) ? camLagRun : camLagWalk, 1f - Mathf.Exp(-dt / 0.5f));
        if (state != State.Quad)
        {
            float v = state == State.Rise ? riseSpeed : state == State.Biped ? bipedSpeed : dropSpeed;
            transform.position += Facing * v * pace * dt;
        }
    }
}
