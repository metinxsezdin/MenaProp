using UnityEngine;

/// Soft areas without bones (throat fur, cheeks, belly). Each one is a single spring; the shader moves the painted vertices by its offset.
[CreateAssetMenu(menuName = "Secondary Motion/Soft Spot Profile")]
public class SoftSpotProfile : ScriptableObject
{
    [System.Serializable] public class Spot
    {
        public string name, bone;
        [Tooltip("Centre in the model's own space, bind pose. The painted area is baked on import by SoftMaskPostprocessor.")] public Vector3 centre;
        [Tooltip("Swings per second.")] public float frequency = 3f;
        [Range(0.05f, 1f)] public float damping = 0.22f;
        [Tooltip("Farthest it may move, metres.")] public float maxOffset = 0.03f;
    }
    [Tooltip("At most four, in the order of the baked masks.")] public Spot[] spots = new Spot[0];
}
