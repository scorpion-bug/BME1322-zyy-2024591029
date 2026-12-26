"""Small randomly initialized classifiers for Assignment 5.

Architectures, module order and initialization follow the supplied course
baselines.py for reproducibility; no pretrained weights or training imports.
ViT explanations expose head-averaged attention, as required by the handout.
"""
import torch
from torch import nn
from torch.nn import functional as F


class SmallMLP(nn.Module):
    def __init__(self, num_classes=7, hidden=256):
        super().__init__()
        self.net = nn.Sequential(
            nn.Flatten(),
            nn.Linear(3 * 28 * 28, hidden), nn.BatchNorm1d(hidden), nn.ReLU(inplace=True),
            nn.Linear(hidden, hidden), nn.BatchNorm1d(hidden), nn.ReLU(inplace=True),
            nn.Linear(hidden, num_classes),
        )

    def forward(self, x):
        return self.net(x)


class SmallCNN(nn.Module):
    def __init__(self, num_classes=7, widths=(48, 96, 192)):
        super().__init__()
        w1, w2, w3 = widths

        def conv_block(in_channels, out_channels):
            return nn.Sequential(
                nn.Conv2d(in_channels, out_channels, 3, padding=1, bias=False),
                nn.BatchNorm2d(out_channels), nn.ReLU(inplace=True),
            )

        self.stem = conv_block(3, w1)
        self.stage1 = nn.Sequential(conv_block(w1, w1), nn.MaxPool2d(2))
        self.stage2 = nn.Sequential(conv_block(w1, w2), conv_block(w2, w2), nn.MaxPool2d(2))
        self.stage3 = nn.Sequential(conv_block(w2, w3), conv_block(w3, w3))
        self.head = nn.Linear(w3, num_classes)

    @property
    def gradcam_layer(self):
        """Last convolutional stage output; (B,192,7,7) for default widths."""
        return self.stage3

    def forward_features(self, x):
        return self.stage3(self.stage2(self.stage1(self.stem(x))))

    def forward(self, x):
        features = self.forward_features(x)
        return self.head(F.adaptive_avg_pool2d(features, 1).flatten(1))


class TransformerBlock(nn.Module):
    def __init__(self, dim=128, heads=4, mlp_ratio=2.0):
        super().__init__()
        self.norm1 = nn.LayerNorm(dim)
        self.attn = nn.MultiheadAttention(dim, heads, batch_first=True)
        self.norm2 = nn.LayerNorm(dim)
        hidden = int(dim * mlp_ratio)
        self.mlp = nn.Sequential(nn.Linear(dim, hidden), nn.GELU(), nn.Linear(hidden, dim))

    def forward(self, x, need_weights=False):
        normalized = self.norm1(x)
        attended, weights = self.attn(
            normalized, normalized, normalized,
            need_weights=need_weights, average_attn_weights=False,
        )
        x = x + attended
        x = x + self.mlp(self.norm2(x))
        # Retain the reference attention computation, then average the four heads.
        return x, weights.mean(dim=1) if need_weights else None


class SmallViT(nn.Module):
    def __init__(self, num_classes=7, img_size=28, patch=4, dim=128, depth=4, heads=4):
        super().__init__()
        if img_size <= 0 or patch <= 0 or img_size % patch:
            raise ValueError("Image size must be positive and divisible by patch size")
        if depth < 1 or heads < 1 or dim < 1 or dim % heads:
            raise ValueError("Positive depth, heads and dimension required; dim must divide by heads")
        self.img_size = img_size
        self.grid = img_size // patch
        self.patch_embed = nn.Conv2d(3, dim, kernel_size=patch, stride=patch)
        self.cls_token = nn.Parameter(torch.zeros(1, 1, dim))
        self.pos_embed = nn.Parameter(torch.zeros(1, self.grid ** 2 + 1, dim))
        self.blocks = nn.ModuleList([TransformerBlock(dim, heads) for _ in range(depth)])
        self.norm = nn.LayerNorm(dim)
        self.head = nn.Linear(dim, num_classes)
        nn.init.trunc_normal_(self.pos_embed, std=0.02)
        nn.init.trunc_normal_(self.cls_token, std=0.02)
        self.apply(self._init)

    @staticmethod
    def _init(module):
        if isinstance(module, nn.Linear):
            nn.init.trunc_normal_(module.weight, std=0.02)
            if module.bias is not None:
                nn.init.zeros_(module.bias)
        elif isinstance(module, nn.LayerNorm):
            nn.init.ones_(module.weight)
            nn.init.zeros_(module.bias)

    def forward(self, x, return_attention=False):
        """Return logits, or (logits, list of four (B,50,50) attention tensors).

        Attention is head-averaged, before rollout/residual correction.
        Input normalization is performed by data.py, not inside the model.
        """
        if x.ndim != 4 or x.shape[1:] != (3, self.img_size, self.img_size):
            raise ValueError(f"Expected (B,3,{self.img_size},{self.img_size}) input")
        tokens = self.patch_embed(x).flatten(2).transpose(1, 2)
        tokens = torch.cat([self.cls_token.expand(x.size(0), -1, -1), tokens], dim=1)
        tokens = tokens + self.pos_embed
        attentions = []
        for block in self.blocks:
            tokens, weights = block(tokens, need_weights=return_attention)
            if return_attention:
                attentions.append(weights)
        logits = self.head(self.norm(tokens)[:, 0])
        return (logits, attentions) if return_attention else logits


def build_model(name, **kwargs):
    """Rebuild a model from its name and constructor kwargs in a checkpoint."""
    constructors = {"mlp": SmallMLP, "cnn": SmallCNN, "vit": SmallViT}
    if name not in constructors:
        raise ValueError(f"Unknown model {name!r}; expected one of {tuple(constructors)}")
    return constructors[name](**kwargs)


def count_parameters(model):
    return sum(parameter.numel() for parameter in model.parameters())
