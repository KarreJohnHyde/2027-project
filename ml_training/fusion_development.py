"""CPU development models for combining frozen binary modality scores."""
from __future__ import annotations

import torch
from torch import nn
from torch.nn.functional import binary_cross_entropy_with_logits

from app.services.fusion_layer import GatedMultimodalFusionLayer


def score_inputs(probabilities: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    if probabilities.ndim != 2 or probabilities.shape[1] != 2 or mask.shape != probabilities.shape or mask.dtype != torch.bool:
        raise ValueError("Expected two score columns and matching boolean masks.")
    selected = probabilities[mask]
    if not torch.isfinite(selected).all() or not ((selected >= 0) & (selected <= 1)).all():
        raise ValueError("Eligible probability scores must be finite and between zero and one.")
    return torch.where(mask, probabilities, 0.5).clamp(1e-5, 1 - 1e-5).logit()


class MaskedScoreFusion(nn.Module):
    def __init__(self):
        super().__init__()
        self.fusion = GatedMultimodalFusionLayer(d_in_image=1, d_in_lab=1, d_common=8, d_attn=4)
        self.output = nn.Linear(8, 1)

    def forward(self, scores, mask):
        vector, weights = self.fusion({"IMAGE": scores[:, :1], "LAB": scores[:, 1:]},
                                      {"IMAGE": mask[:, 0], "LAB": mask[:, 1]})
        return self.output(vector).squeeze(-1), weights


def fit_scores(probabilities, mask, targets, *, seed=20261119, steps=100):
    scores = score_inputs(probabilities, mask)
    complete = mask.all(dim=1)
    present = mask.any(dim=1)
    if targets.shape != mask.shape[:1] or not ((targets == 0) | (targets == 1)).all():
        raise ValueError("One binary target per row is required.")
    if len(targets[complete].unique()) != 2 or steps < 1:
        raise ValueError("Both labels on complete training pairs and positive training steps are required.")
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(seed)
        stacker = nn.Linear(2, 1)
        gated = MaskedScoreFusion()
        optimizer = torch.optim.AdamW([*stacker.parameters(), *gated.parameters()], lr=0.03)
        for _ in range(steps):
            # Keep actual missingness and simulate loss of one modality for some complete rows.
            dropped = mask.clone()
            drop = complete & (torch.rand(len(mask)) < 0.3)
            dropped[drop, torch.randint(2, (int(drop.sum()),))] = False
            simple = stacker(scores[complete]).squeeze(-1)
            learned, _ = gated(scores[present], dropped[present])
            loss = (binary_cross_entropy_with_logits(simple, targets[complete])
                    + binary_cross_entropy_with_logits(learned, targets[present]))
            if not torch.isfinite(loss):
                raise ValueError("Nonfinite fusion training loss.")
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
    return stacker.eval(), gated.eval()


@torch.inference_mode()
def predict_scores(probabilities, mask, stacker, gated):
    scores = score_inputs(probabilities, mask)
    both = mask.all(dim=1)
    learned, weights = gated(scores, mask)
    empty = float("nan")
    return {
        "image": probabilities[:, 0].masked_fill(~mask[:, 0], empty),
        "lab": probabilities[:, 1].masked_fill(~mask[:, 1], empty),
        "late_mean": probabilities.mean(dim=1).masked_fill(~both, empty),
        "late_stacker": stacker(scores).squeeze(-1).sigmoid().masked_fill(~both, empty),
        "masked_gate": learned.sigmoid().masked_fill(~mask.any(dim=1), empty),
    }, weights
