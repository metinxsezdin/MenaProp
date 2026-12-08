# Quadruped walk checklist (from an animator's list of common mistakes)

Source: Filippo Dattola, "Quadruped Animation: Common Mistakes and Fixes", squashnstretch.net
(https://squashnstretch.net/quadruped-animation-mistakes/), with two companion pages on the same site
(creature animation for VFX, dinosaur workflow). Paraphrased; read the page for the full argument. The site gives
principles, not joint positions or angles: those come from the mesh and the reference clip (see workflow.md).

Check a walk against these, most important first. In brackets: how this skill checks or does it.

1. **A walk is four beats, not diagonal pairs.** Feet land one at a time in lateral order: hind-left, front-left,
   hind-right, front-right, with three feet (briefly two) on the ground. Diagonal pairs moving together is a trot;
   a walk built on that timing reads as a slow, floaty trot. [`refmatch.py paws`: count the touch-downs; four
   separate ones per cycle. `swing_mid` in the params.]
2. **Name the gait before animating** and count the beats on the timeline. The order of footfalls is the same for
   a horse and a dog; what changes with size is the rhythm.
3. **Planted feet do not move.** Scrub one foot through its contact with a ground plane visible: if it moves at
   all, the cycle is off. For a travelling walk the root must move exactly stride length x strides per cycle,
   measured, never by eye. [`walk.py` prints the planted-paw miss; equal `speed_arm` and `speed_leg`.]
4. **Weight.** Follow the centre of mass at every step; the body reacts after each foot lands; heavier animals
   take longer over everything. Even timing for every foot and a body that does not answer the feet looks like
   floating. [The two body bobs and the lateral shift in `walk.py`; cycle length read from the reference.]
5. **Work from reference frame by frame.** Mark contact, passing and lift for each leg; study timing and spacing,
   not only poses; compare your frames with the reference's frames before moving on. Playing it at full speed and
   animating from memory is the mistake. [The whole match loop.]
6. **Legs keep their pattern.** Consistent spacing within each phase; no colliding, no floating; clear contact
   poses first, curves after.
7. **The spine is a wave**, hips leading, then mid-spine, shoulders, neck; never all on the same frame. For
   creature rigs the site suggests offsetting each spine control by one to three frames. [Pelvis and chest yaw
   and roll with different phases; spine bones share them out.]
8. **Overlap from the first pass**: follow-through in spine, tail and shoulders, not everything at once.
9. **Head and tail last, and late**: driven by the body's momentum with a small delay, never on a rhythm of their
   own, never frozen. [Head nod phase after the front footfall; tail lag per bone.]
10. **Check arcs** of the paws, hips and head before polishing.
11. **Match gait to speed.** A trot pattern at gallop speed is a common junior error.
12. **A turn is not a walk on a curve.** Inner legs take shorter steps, outer legs longer; weight goes to the
    outer side; hips and shoulders bend to one side; seen from above the footprints must not lie on two parallel
    lines. [Not built yet.]
13. **Slopes change the walk.** Downhill: body back, hind legs folded under, front legs reaching to brake. Uphill:
    body forward, front legs folded, hind legs driving. [Not built yet.]
14. **Work in passes**: root and leg placement, then spine with head and tail overlap, then secondary motion, then
    polish; look at each pass before the next.
15. **Use reference for its principle**, then rebuild it for this animal's anatomy; do not copy one-to-one.
