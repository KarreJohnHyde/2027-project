"""Masked gated multimodal fusion layer (Equations 8-10 of the IEEE manuscript).

Kept apart from fusion_service so the case-level gate imports without PyTorch: the gate
never evaluates this layer (no validated paired cohort or encoders exist); unit tests
exercise the mathematics with explicit synthetic tensors."""

from typing import Dict, Tuple

import torch
import torch.nn as nn


class GatedMultimodalFusionLayer(nn.Module):
    """
    Masked Gated Multimodal Fusion as defined in Equations 8-10.
    """
    def __init__(self, d_in_image: int = 64, d_in_ecg: int = 64, d_in_report: int = 64,
                 d_common: int = 64, d_attn: int = 32, *, d_in_lab: int | None = None):
        super().__init__()
        self.d_common = d_common
        # Linear projection matrices W_k
        self.w_image = nn.Linear(d_in_image, d_common, bias=False)
        self.w_ecg = nn.Linear(d_in_ecg, d_common, bias=False)
        self.w_report = nn.Linear(d_in_report, d_common, bias=False)
        self.w_lab = nn.Linear(d_in_lab, d_common, bias=False) if d_in_lab is not None else None

        # Attention gating parameters W_g, b, v
        self.w_g = nn.Linear(d_common, d_attn, bias=True)
        self.v = nn.Parameter(torch.randn(d_attn, 1))

    def forward(
        self,
        z_dict: Dict[str, torch.Tensor],
        mask_dict: Dict[str, int | torch.Tensor]
    ) -> Tuple[torch.Tensor, Dict[str, torch.Tensor]]:
        """
        Boolean tensor masks address individual samples. All-missing samples
        receive zero features and weights so the caller can abstain.
        """
        encoders = {"IMAGE": self.w_image, "ECG": self.w_ecg, "REPORT": self.w_report}
        if self.w_lab is not None:
            encoders["LAB"] = self.w_lab
        projections, masks = {}, {}
        for modality, encoder in encoders.items():
            embedding = z_dict.get(modality)
            mask = mask_dict.get(modality, 0)
            if isinstance(mask, torch.Tensor):
                if embedding is None or mask.dtype != torch.bool or mask.shape != embedding.shape[:-1]:
                    raise ValueError("Tensor masks require a corresponding embedding and matching boolean batch shape.")
                present = mask.to(device=embedding.device)
                # Mask before projection so unavailable NaN inputs have zero gradient.
                embedding = torch.where(present.unsqueeze(-1), embedding, 0)
            elif mask == 1 and embedding is not None:
                present = torch.ones(embedding.shape[:-1], dtype=torch.bool, device=embedding.device)
            else:
                continue
            projections[modality] = encoder(embedding)
            masks[modality] = present

        if not projections:
            raise ValueError("No active modalities available for fusion.")

        projected = torch.stack(list(projections.values()), dim=-2)
        available = torch.stack(list(masks.values()), dim=-1)
        logits = (torch.tanh(self.w_g(projected)) @ self.v).squeeze(-1)
        logits = logits.masked_fill(~available, -torch.inf)
        safe_logits = torch.where(available.any(dim=-1, keepdim=True), logits, 0)
        weights = torch.softmax(safe_logits, dim=-1).masked_fill(~available, 0)
        active_weights = dict(zip(projections, weights.unbind(dim=-1), strict=True))
        zero = torch.zeros_like(weights[..., 0])
        return (weights.unsqueeze(-1) * projected).sum(dim=-2), {
            modality: active_weights.get(modality, zero) for modality in encoders
        }
