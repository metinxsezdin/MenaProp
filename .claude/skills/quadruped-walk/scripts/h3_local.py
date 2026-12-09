"""A reference clip from MiniMax H3 running on this computer in ComfyUI (no credits). Plain Python, no packages.

  python h3_local.py start.png prompt.txt out.mp4 [--server http://127.0.0.1:8189] [--seconds 8] [--size 1280x704]
                     [--seed 1] [--steps 4] [--lora <file>] [--mode r2v|fl2v] [--ref-video clip.mp4 ...] [--keep-models]

When the clip is saved it asks ComfyUI to unload its models and free the GPU (--keep-models: leave them loaded).

r2v (default): the H3 reference model with the 4-step Turbo Fusion LoRA (lightx2v/Minimax-H3-Turbo-Fusion, the
`pruned/` file to go with the pruned model), Euler, shift 12 / 3, 4 steps. The picture is reference <Picture 1>
and is also pinned as the first and the last frame, so the animal starts and ends in its rest pose and a four-view
layout holds. Write "<Picture 1>" in the prompt.
--ref-video (r2v, up to three, 2-15 s, 24 fps): motion references, <Video 1>, <Video 2>... in the order given. Our own
clip rendered from the side ("run like <Video 1>, but faster") shows the model our animal moving.
Freeing: ComfyUI keeps about 11 GB on the card otherwise, and BEN2 (ref_masks.py) on the same card then made a mask
every few seconds instead of 1.5 a second. --keep-models between H3 runs of a batch (reloading the models costs time);
--free is still accepted (it is the default now).
fl2v: the first-last-frame model, no LoRA, res_multistep, 20 steps (2.5 times slower here, same kind of motion).

Size must be a multiple of 32 (1280x704 for 720p); length is 24 fps, snapped to 17k + 5 frames (8 s = 192).
The ComfyUI server must be running with the MiniMax H3 models in its model folders; names below are the ones used.
Prints the time it took. An RTX 3080 Ti (12 GB) did 4 steps at 1280x704, 8 s in about 5 minutes."""
import json, os, sys, time, uuid, urllib.parse, urllib.request

a = sys.argv[1:]
def opt(n, d): return a[a.index(n) + 1] if n in a else d
if len(a) < 3 or a[0].startswith("--"): sys.exit(__doc__)
image, prompt_file, out = a[0], a[1], os.path.abspath(a[2])
server = opt("--server", "http://127.0.0.1:8189").rstrip("/"); mode = opt("--mode", "r2v")
W, H = (int(x) for x in opt("--size", "1280x704").split("x")); seed = int(opt("--seed", "1"))
n = round(float(opt("--seconds", "8")) * 24); n = max(5, n + (5 - n) % 17)
steps = int(opt("--steps", "4" if mode == "r2v" else "20"))
lora = opt("--lora", "minimax_h3_ref2v_turbo_fusion_4step_v1.0_lite_r32_pruned_comfyui.safetensors")
prompt = open(prompt_file, encoding="utf-8").read()
if W % 32 or H % 32: sys.exit("H3 size must be a multiple of 32, e.g. 1280x704")

def upload(path, kind):
    boundary = uuid.uuid4().hex; name = "h3_" + uuid.uuid4().hex[:8] + os.path.splitext(path)[1].lower()
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\nContent-Type: {kind}\r\n\r\n").encode() \
        + open(path, "rb").read() + f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n--{boundary}--\r\n".encode()
    return json.load(urllib.request.urlopen(urllib.request.Request(server + "/upload/image", body, {"Content-Type": "multipart/form-data; boundary=" + boundary})))["name"]
up = {"name": upload(image, "image/png")}
videos = [a[i + 1] for i, x in enumerate(a) if x == "--ref-video"][:3]

g = {"2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", "type": "minimax", "device": "default"}},
     "3": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_h3_video_vae_fp16.safetensors"}},
     "4": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_h3_audio_vae_fp32.safetensors"}},
     "5": {"class_type": "LoadImage", "inputs": {"image": up["name"]}},
     "7": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
     "8": {"class_type": "BasicGuider", "inputs": {"model": ["1", 0], "conditioning": ["6", 0]}},
     "10": {"class_type": "BasicScheduler", "inputs": {"model": ["1", 0], "scheduler": "simple", "steps": steps, "denoise": 1.0}},
     "11": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["7", 0], "guider": ["8", 0], "sampler": ["9", 0], "sigmas": ["10", 0], "latent_image": ["6a", 1]}},
     "12": {"class_type": "VAEDecode", "inputs": {"samples": ["11", 0], "vae": ["3", 0]}},
     "13": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["11", 0], "vae": ["4", 0]}},
     "14": {"class_type": "CreateVideo", "inputs": {"images": ["12", 0], "audio": ["13", 0], "fps": 24}},
     "15": {"class_type": "SaveVideo", "inputs": {"video": ["14", 0], "filename_prefix": "h3_local/" + os.path.splitext(os.path.basename(out))[0], "format": "auto", "codec": "auto"}}}
if mode == "r2v":
    g.update({"1a": {"class_type": "UNETLoader", "inputs": {"unet_name": "minimax_h3_ref2va_pruned_int8_convrot.safetensors", "weight_dtype": "default"}},
              "1b": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1a", 0], "lora_name": lora, "strength_model": 1.0}},
              "1": {"class_type": "MiniMaxH3SigmaShift", "inputs": {"model": ["1b", 0], "shift_video": 12.0, "shift_audio": 3.0}},
              "6a": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {"clip": ["2", 0], "vae": ["3", 0], "audio_vae": ["4", 0], "prompt": prompt, "width": W, "height": H, "length": n, "ref_image_size": "match", "ref_images.ref_image_0": ["5", 0]}},
              "6b": {"class_type": "MiniMaxH3AddGuide", "inputs": {"positive": ["6a", 0], "vae": ["3", 0], "latent": ["6a", 1], "image": ["5", 0], "frame_idx": 0}},
              "6": {"class_type": "MiniMaxH3AddGuide", "inputs": {"positive": ["6b", 0], "vae": ["3", 0], "latent": ["6a", 1], "image": ["5", 0], "frame_idx": -1}},
              "9": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}}})
    for i, v in enumerate(videos):
        g["v%d" % i] = {"class_type": "LoadVideo", "inputs": {"file": upload(v, "video/mp4")}}
        g["vc%d" % i] = {"class_type": "GetVideoComponents", "inputs": {"video": ["v%d" % i, 0]}}
        g["6a"]["inputs"]["ref_videos.ref_video_%d" % i] = ["vc%d" % i, 0]
else:
    g.update({"1": {"class_type": "UNETLoader", "inputs": {"unet_name": "minimax_h3_fl2va_pruned_int8_convrot.safetensors", "weight_dtype": "default"}},
              "6": {"class_type": "MiniMaxH3ImageToVideo", "inputs": {"clip": ["2", 0], "vae": ["3", 0], "prompt": prompt, "width": W, "height": H, "length": n, "first_frame": ["5", 0], "last_frame": ["5", 0]}},
              "9": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "res_multistep"}}})
    g["11"]["inputs"]["latent_image"] = ["6", 1]

t0 = time.time()
try:
    pid = json.load(urllib.request.urlopen(urllib.request.Request(server + "/prompt", json.dumps({"prompt": g}).encode(), {"Content-Type": "application/json"})))["prompt_id"]
except urllib.error.HTTPError as e:
    sys.exit("H3 refused: " + e.read().decode("utf-8", "replace")[:1500])
print("H3 queued", pid, mode, len(videos), "ref videos", f"{W}x{H}", n, "frames", steps, "steps", flush=True)
while True:
    time.sleep(10); h = json.load(urllib.request.urlopen(server + "/history/" + pid))
    if pid in h: break
st = h[pid]["status"]
for m in st.get("messages", []):
    if m[0] == "execution_error": sys.exit("H3 failed: " + json.dumps(m[1])[:1500])
f = h[pid]["outputs"]["15"]["images"][0]
q = urllib.parse.urlencode({"filename": f["filename"], "subfolder": f["subfolder"], "type": f["type"]})
os.makedirs(os.path.dirname(out), exist_ok=True); open(out, "wb").write(urllib.request.urlopen(server + "/view?" + q).read())
print("H3 done", out, round(time.time() - t0), "s")
# Empty the GPU when done: the H3 models otherwise stay in VRAM and the next GPU job (BEN2 masks, Blender) crawls
# (BEN2 ran at a frame every ~10 s next to them, 1.3 frames a second after). --keep-models skips it, for a batch of clips.
if "--keep-models" not in a:
    try:
        urllib.request.urlopen(urllib.request.Request(server + "/free", json.dumps({"unload_models": True, "free_memory": True}).encode(), {"Content-Type": "application/json"}), timeout=30)
        print("H3 GPU freed (ComfyUI models unloaded)")
    except Exception as e:
        print("H3 could not free the GPU:", e)
