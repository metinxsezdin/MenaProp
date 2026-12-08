// Demo for QuadrupedRig: the animal trots, spots a "mouse" on the ground ahead, turns its gaze to it, and pounces on it.
// Animator: a looping "Trot" state and a "Pounce" state, a trigger "Pounce"; the Trot -> Pounce transition has an exit
// time at the trot frame the take-off was made for (QuadrupedDemoBuilder sets this up). Nothing here is fox-specific
// except the two numbers under "Pounce", which belong to the clips.
using UnityEngine;

public class QuadrupedDemoDriver : MonoBehaviour
{
    public Animator animator; public QuadrupedRig rig; public Transform mouse;
    [Header("Timing")]
    public float trotSeconds = 2.5f;
    [Tooltip("The mouse appears at least this long before the take-off, so the gaze has time to get there.")]
    public float spotLead = 1.3f;
    [Header("Pounce (from the clips)")]
    [Tooltip("Share of the trot cycle at which the take-off clip takes over (the transition's exit time).")]
    public float takeOverPhase = 25f / 30f;
    [Tooltip("How far ahead of the animal's place at take-over the front paws come down, in hip heights.")]
    public float landAhead = 2.3f;

    int phase; float timer, wait, speed; Vector3 lastPos; bool sawPounce, hasLast, asked;
    [System.NonSerialized] public int pounces; [System.NonSerialized] public float lastMiss = -1f;

    void Update() { Step(Time.deltaTime); }

    public void Step(float dt)
    {
        if (!animator || !rig) return;
        var st = animator.GetCurrentAnimatorStateInfo(0); bool trot = st.IsName("Trot") && !animator.IsInTransition(0);
        Vector3 fwd = rig.Facing;
        if (hasLast && dt > 0f) speed = Mathf.Lerp(speed, Vector3.Dot(transform.position - lastPos, fwd) / dt, 0.15f);
        lastPos = transform.position; hasLast = true; timer += dt;
        if (phase == 0 && trot && timer > trotSeconds)
        {
            float ph = st.normalizedTime % 1f; wait = ((takeOverPhase - ph + 1f) % 1f) * st.length;
            while (wait < spotLead) wait += st.length;
            Vector3 p = transform.position + fwd * (speed * wait + landAhead * rig.HipHeight);
            if (mouse) { mouse.position = p; mouse.gameObject.SetActive(true); rig.lookTarget = mouse; }
            phase = 1; sawPounce = false; asked = false;
        }
        else if (phase == 1)
        {
            wait -= dt;
            // Ask ONCE, when only the next exit time can take it. Asked every frame, the trigger was set again during the
            // transition's own frames, stayed set, and fired a second pounce by itself one cycle after the first was over.
            if (wait < 0.5f * st.length && !asked) { animator.SetTrigger("Pounce"); asked = true; }
            if (st.IsName("Pounce")) { sawPounce = true; phase = 2; pounces++; animator.ResetTrigger("Pounce"); }
        }
        else if (phase == 2)
        {
            if (st.IsName("Pounce") && st.normalizedTime > 0.45f && lastMiss < 0f && mouse)      // down on it: how far off?
            {
                Vector3 paws = Vector3.zero; int n = 0;
                foreach (var L in rig.legs) if (L.name.StartsWith("arm_")) { paws += L.toe.position; n++; }
                if (n > 0) { Vector3 d = paws / n - mouse.position; d -= transform.up * Vector3.Dot(d, transform.up); lastMiss = d.magnitude; }
            }
            if (trot) { phase = 0; timer = 0f; rig.lookTarget = null; if (mouse) mouse.gameObject.SetActive(false); }
        }
        if (phase != 2) lastMiss = phase == 0 ? lastMiss : -1f;
    }
}
