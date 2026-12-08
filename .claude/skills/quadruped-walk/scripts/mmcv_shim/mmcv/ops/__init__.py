"""Stand-in for mmcv.ops.MultiScaleDeformableAttention in plain PyTorch (grid_sample), so no compiled CUDA extension is
needed. Same parameter names and maths as mmcv 2.2 (Deformable DETR attention), so the released checkpoints load."""
import torch, torch.nn as nn, torch.nn.functional as F

def multi_scale_deformable_attn_pytorch(value, spatial_shapes, sampling_locations, attention_weights):
    bs, _, heads, dims = value.shape
    _, nq, _, levels, points, _ = sampling_locations.shape
    shapes = [(int(h), int(w)) for h, w in spatial_shapes]
    value_list = value.split([h * w for h, w in shapes], dim=1); grids = 2 * sampling_locations - 1; out = []
    for lvl, (h, w) in enumerate(shapes):
        v = value_list[lvl].flatten(2).transpose(1, 2).reshape(bs * heads, dims, h, w)
        g = grids[:, :, :, lvl].transpose(1, 2).flatten(0, 1)
        out.append(F.grid_sample(v, g, mode="bilinear", padding_mode="zeros", align_corners=False))
    aw = attention_weights.transpose(1, 2).reshape(bs * heads, 1, nq, levels * points)
    o = (torch.stack(out, dim=-2).flatten(-2) * aw).sum(-1).view(bs, heads * dims, nq)
    return o.transpose(1, 2).contiguous()

class MultiScaleDeformableAttention(nn.Module):
    def __init__(self, embed_dims=256, num_heads=8, num_levels=4, num_points=4, im2col_step=64, dropout=0.1,
                 batch_first=False, norm_cfg=None, init_cfg=None, value_proj_ratio=1.0):
        super().__init__()
        self.dropout = nn.Dropout(dropout); self.batch_first = batch_first
        self.embed_dims, self.num_levels, self.num_heads, self.num_points = embed_dims, num_levels, num_heads, num_points
        self.sampling_offsets = nn.Linear(embed_dims, num_heads * num_levels * num_points * 2)
        self.attention_weights = nn.Linear(embed_dims, num_heads * num_levels * num_points)
        vp = int(embed_dims * value_proj_ratio)
        self.value_proj = nn.Linear(embed_dims, vp); self.output_proj = nn.Linear(vp, embed_dims)
    def init_weights(self): pass
    def forward(self, query, key=None, value=None, identity=None, query_pos=None, key_padding_mask=None,
                reference_points=None, spatial_shapes=None, level_start_index=None, **kwargs):
        if value is None: value = query
        if identity is None: identity = query
        if query_pos is not None: query = query + query_pos
        if not self.batch_first: query = query.permute(1, 0, 2); value = value.permute(1, 0, 2)
        bs, nq, _ = query.shape; nv = value.shape[1]
        value = self.value_proj(value)
        if key_padding_mask is not None: value = value.masked_fill(key_padding_mask[..., None], 0.0)
        value = value.view(bs, nv, self.num_heads, -1)
        so = self.sampling_offsets(query).view(bs, nq, self.num_heads, self.num_levels, self.num_points, 2)
        aw = self.attention_weights(query).view(bs, nq, self.num_heads, self.num_levels * self.num_points).softmax(-1)
        aw = aw.view(bs, nq, self.num_heads, self.num_levels, self.num_points)
        if reference_points.shape[-1] == 2:
            norm = torch.stack([spatial_shapes[..., 1], spatial_shapes[..., 0]], -1)
            loc = reference_points[:, :, None, :, None, :] + so / norm[None, None, None, :, None, :]
        else:
            loc = reference_points[:, :, None, :, None, :2] + so / self.num_points * reference_points[:, :, None, :, None, 2:] * 0.5
        out = self.output_proj(multi_scale_deformable_attn_pytorch(value, spatial_shapes, loc, aw))
        if not self.batch_first: out = out.permute(1, 0, 2)
        return self.dropout(out) + identity
