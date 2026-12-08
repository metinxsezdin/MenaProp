using UnityEngine;

/// Settings of one soft part (tail, ear, dewlap). One asset per animal and part.
[CreateAssetMenu(menuName = "Secondary Motion/Spring Chain Profile")]
public class SpringChainProfile : ScriptableObject
{
    [Tooltip("Bone names from root to tip. A SpringChain can name its own instead (left and right ear share a profile).")]
    public string[] bones = { "tail_a", "tail_b", "tail_c", "tail_d", "tail_e" };
    [Header("Motion")]
    [Tooltip("Blend between the rig's animation (0) and the simulation (1), root and tip.")] [Range(0f, 1f)] public float blendRoot = 1f;
    [Range(0f, 1f)] public float blendTip = 1f;
    [Tooltip("Swings per second. Lower = looser and slower.")] [Range(0.3f, 12f)] public float frequencyRoot = 3.2f;
    [Range(0.3f, 12f)] public float frequencyTip = 1.6f;
    [Tooltip("0 = swings for ever, 1 = returns without swinging past.")] [Range(0.05f, 1.5f)] public float dampingRatio = 0.3f;
    [Tooltip("Extra sag, metres per second squared.")] public float gravity = 1f;
    [Tooltip("Largest bend away from the animated pose, per bone (degrees).")] public float maxBend = 40f;
    [Header("Ground")]
    public bool collideGround = true;
    [Tooltip("Visible radius in metres, root and tip.")] public float radiusRoot = 0.15f, radiusTip = 0.11f;
    [Tooltip("Share of the visible radius that is solid. The rest sinks in and is squashed by the shader.")]
    [Range(0.2f, 1f)] public float solidCore = 0.8f;
    [Tooltip("The bones slow down over this height before they rest, metres. 0 = they stop dead.")] [Range(0f, 0.1f)] public float landingSoftness = 0.04f;
    [Tooltip("Firmness against the ground: the share of the skin below the bone that does not give. 0.4 = water balloon, 0.65 = firm silicone, 1 = hard. Needs Skin Below; without it Solid Core is used.")]
    [Range(0.2f, 1f)] public float firmness = 0.65f;
    [Tooltip("Steepest way up from one joint to the next while lying on the ground, 0..1 of the bone's length.")] [Range(0.1f, 0.95f)] public float maxRise = 0.65f;
    [Tooltip("Landing wobble: how far it sinks in and springs back, per m/s of impact, and how fast.")] public float wobble = 0.5f;
    public float wobbleFrequency = 5f; [Range(0.05f, 1f)] public float wobbleDamping = 0.35f;
    [Tooltip("The top swells up by this share of what the ground presses in.")] [Range(0f, 1f)] public float topRise = 0.35f;
    [Tooltip("Share of sideways speed kept per second while touching.")] [Range(0f, 1f)] public float slide = 0.05f;
    [Header("Squish (shader, only while touching)")]
    [Tooltip("Skin below and above the bone line at every joint and the tip, metres. Measured from the mesh by the editor.")] public float[] skinBelow = new float[0];
    public float[] skinAbove = new float[0];
    [Tooltip("Volume preservation: what is lost in height is added in width. 1 = all of it.")] [Range(0f, 1.5f)] public float volume = 0.5f;
    [Tooltip("Widest the part may get, times its own width.")] public float maxSpread = 2f;
    [Tooltip("The shader fades in over this distance before contact, metres.")] public float contactMargin = 0.05f;
    [Tooltip("Rounding of the edge where the skin meets the ground, metres. Larger = softer, rounder edge.")] [Range(0.005f, 0.15f)] public float contactSoftness = 0.07f;
    [Tooltip("Sideways swelling per metre pressed in.")] public float bulge = 0.15f;
    [Tooltip("Height above the ground over which the swelling fades, metres.")] public float bulgeHeight = 0.1f;
}
